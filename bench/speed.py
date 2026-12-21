"""TPS and TTFT speed benchmark runner (PolyStrata native benchmark + engine-agnostic API streaming)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from bench.client import resolve_model, stream_chat_completion


def _sanitize_model_id(model_id: str) -> str:
    """Replace local model directory / repo absolute paths in reported model IDs (INTERFACE.md I6 / R07)."""
    from bench.eval import sanitize_server_args

    return sanitize_server_args(model_id)


def percentile(values: list[float], p: float) -> float | None:
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return round(s[0], 3)
    k = (len(s) - 1) * (p / 100.0)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return round(s[int(k)], 3)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 3)


class NvidiaSmiSampler(threading.Thread):
    """Samples peak GPU memory used (MiB) via nvidia-smi while a request runs."""

    def __init__(self, interval_s: float = 0.5) -> None:
        super().__init__(daemon=True)
        self.interval_s = interval_s
        self._stop_event = threading.Event()
        self.samples_mib: list[float] = []
        self._exe = shutil.which("nvidia-smi")

    def run(self) -> None:
        if not self._exe:
            return
        while not self._stop_event.is_set():
            try:
                out = subprocess.check_output(
                    [self._exe, "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                    stderr=subprocess.DEVNULL,
                    text=True,
                    timeout=3,
                )
                for line in out.strip().splitlines():
                    line = line.strip()
                    if line:
                        self.samples_mib.append(float(line))
            except (OSError, ValueError, subprocess.SubprocessError):
                pass
            self._stop_event.wait(self.interval_s)

    def stop_and_peak_gib(self) -> float | None:
        self._stop_event.set()
        self.join(timeout=2.0)
        if not self.samples_mib:
            return None
        return round(max(self.samples_mib) / 1024.0, 2)


def run_polystrata_benchmark(
    polystrata_dir: Path,
    model_name: str,
    out_path: Path,
    *,
    port: int | None = None,
    max_tokens: int = 256,
    prompt_tokens: str = "2000,8000",
    keep_run1: bool = False,
) -> dict[str, Any]:
    """Run `python polystrata.py benchmark --json` twice and save the SECOND run to out_path (A3/I6)."""
    poly_dir_abs = polystrata_dir.resolve()
    poly_script = poly_dir_abs / "polystrata.py"
    if not poly_script.is_file():
        raise FileNotFoundError(f"polystrata.py not found at {poly_script}")

    venv_py = poly_dir_abs / "terminal" / ".venv" / "Scripts" / "python.exe"
    python_exe = str(venv_py.resolve()) if venv_py.is_file() else sys.executable

    out_abs = out_path.resolve()
    out_abs.parent.mkdir(parents=True, exist_ok=True)
    run1_path = out_abs.with_name(out_abs.stem + ".run1.json")

    def _cmd(target: Path) -> list[str]:
        cmd = [
            python_exe,
            str(poly_script),
            "benchmark",
            "--model",
            model_name,
            "--max-tokens",
            str(max_tokens),
            "--prompt-tokens",
            prompt_tokens,
            "--json",
            str(target),
        ]
        if port is not None:
            cmd.extend(["--port", str(port)])
        return cmd

    # Run 1 (warm OS page cache)
    subprocess.run(_cmd(run1_path), cwd=str(poly_dir_abs), check=True)
    # Run 2 (measured result saved to speed.json)
    subprocess.run(_cmd(out_abs), cwd=str(poly_dir_abs), check=True)

    data = json.loads(out_abs.read_text(encoding="utf-8"))
    if not keep_run1 and run1_path.exists():
        run1_path.unlink()
    return data


def _make_prompt_messages(target_chars: int) -> list[dict[str, str]]:
    if target_chars <= 200:
        user_text = "Summarize the difference between a debit card and a credit card in four concise sentences."
    else:
        chunk = (
            "Customer banking support reference: card arrival delays, exchange rate inquiries, "
            "lost or stolen card lock procedures, failed top-up troubleshooting, and PIN recovery steps. "
        )
        repeated = (chunk * (1 + target_chars // len(chunk)))[:target_chars]
        user_text = (
            "Read the banking reference notes below and summarize the main topics in four concise sentences.\n\n"
            + repeated
        )
    return [
        {"role": "system", "content": "You are a concise banking support assistant."},
        {"role": "user", "content": user_text},
    ]


def run_api_benchmark(
    base_url: str,
    *,
    model: str | None = None,
    max_tokens: int = 128,
    prompt_specs: list[tuple[str, int]] | None = None,
    warmup: int = 1,
    repeats: int = 2,
    disable_thinking: bool = True,
    thinking_field: str = "chat_template_kwargs",
    api_key: str = "",
    timeout: float = 300.0,
    sample_vram: bool = True,
) -> dict[str, Any]:
    """Engine-agnostic streaming benchmark measuring TTFT (ms) and decode TPS via /v1/chat/completions."""
    resolved_model = resolve_model(base_url, model=model, api_key=api_key, timeout=min(timeout, 15.0))
    specs = prompt_specs or [("short", 120), ("medium", 2000)]

    for _ in range(max(0, warmup)):
        stream_chat_completion(
            base_url,
            _make_prompt_messages(120),
            model=resolved_model,
            temperature=0.0,
            max_tokens=min(32, max_tokens),
            disable_thinking=disable_thinking,
            thinking_field=thinking_field,
            api_key=api_key,
            timeout=timeout,
        )

    runs: list[dict[str, Any]] = []
    for name, char_len in specs:
        msgs = _make_prompt_messages(char_len)
        for rep in range(1, max(1, repeats) + 1):
            sampler = NvidiaSmiSampler() if sample_vram else None
            if sampler:
                sampler.start()
            m = stream_chat_completion(
                base_url,
                msgs,
                model=resolved_model,
                temperature=0.0,
                max_tokens=max_tokens,
                disable_thinking=disable_thinking,
                thinking_field=thinking_field,
                api_key=api_key,
                timeout=timeout,
            )
            vram_peak = sampler.stop_and_peak_gib() if sampler else None
            runs.append(
                {
                    "prompt": f"{name}" if repeats == 1 else f"{name}#{rep}",
                    "prompt_chars": char_len,
                    "prompt_tokens": m.prompt_tokens,
                    "output_tokens": m.completion_tokens,
                    "ttft_ms": m.ttft_ms,
                    "ttft_s": round(m.ttft_ms / 1000.0, 3) if m.ttft_ms is not None else None,
                    "total_ms": m.total_ms,
                    "decode_ms": m.decode_ms,
                    "decode_tok_s": m.decode_tps,
                    "overall_tok_s": m.overall_tps,
                    "vram_peak_gib": vram_peak,
                    "finish_reason": m.finish_reason,
                }
            )

    ttfts = [r["ttft_ms"] for r in runs if isinstance(r.get("ttft_ms"), (int, float))]
    tps_vals = [r["decode_tok_s"] for r in runs if isinstance(r.get("decode_tok_s"), (int, float))]
    vrams = [r["vram_peak_gib"] for r in runs if isinstance(r.get("vram_peak_gib"), (int, float))]

    return {
        "mode": "api",
        "model": _sanitize_model_id(resolved_model),
        "base_url": base_url,
        "max_tokens": max_tokens,
        "created_at": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(),
        "runs": runs,
        "summary": {
            "ttft_ms_p50": percentile(ttfts, 50),
            "ttft_ms_p95": percentile(ttfts, 95),
            "decode_tok_s_mean": round(sum(tps_vals) / len(tps_vals), 2) if tps_vals else None,
            "vram_peak_gib": max(vrams) if vrams else None,
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Measure TTFT and TPS (PolyStrata native or OpenAI streaming API)")
    ap.add_argument("--mode", choices=["polystrata", "api"], default="api")
    ap.add_argument("--out", required=True, help="Output JSON path (e.g. results/B0-polystrata-base/speed.json)")
    # PolyStrata native mode options
    ap.add_argument("--polystrata-dir", default="third_party/PolyStrata")
    ap.add_argument("--model", default=None, help="Model name (required for polystrata mode; optional for api mode)")
    ap.add_argument("--port", type=int, default=None)
    ap.add_argument("--prompt-tokens", default="2000,8000")
    ap.add_argument("--keep-run1", action="store_true")
    # API mode options
    ap.add_argument("--base-url", default="http://127.0.0.1:8080/v1")
    ap.add_argument("--max-tokens", type=int, default=256)
    ap.add_argument("--warmup", type=int, default=1)
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--api-key", default="")
    ap.add_argument("--no-vram-sample", action="store_true")
    ap.add_argument(
        "--thinking-field",
        choices=["chat_template_kwargs", "reasoning_effort", "none"],
        default="chat_template_kwargs",
    )
    ap.add_argument("--timeout", type=float, default=300.0)
    args = ap.parse_args(argv)

    out_path = Path(args.out)
    if args.mode == "polystrata":
        if not args.model:
            ap.error("--model is required when --mode polystrata")
        report = run_polystrata_benchmark(
            Path(args.polystrata_dir),
            args.model,
            out_path,
            port=args.port,
            max_tokens=args.max_tokens,
            prompt_tokens=args.prompt_tokens,
            keep_run1=args.keep_run1,
        )
    else:
        report = run_api_benchmark(
            args.base_url,
            model=args.model,
            max_tokens=args.max_tokens,
            warmup=args.warmup,
            repeats=args.repeats,
            thinking_field=args.thinking_field,
            api_key=args.api_key,
            timeout=args.timeout,
            sample_vram=not args.no_vram_sample,
        )
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    print(f"Wrote speed benchmark to {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
