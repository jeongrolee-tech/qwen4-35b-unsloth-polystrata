"""Generate results/COMPARE.md from evaluation runs (docs/TASKS.md A6, docs/INTERFACE.md I6)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass
class EvalRun:
    dir_path: Path
    metrics: dict[str, Any]
    predictions: dict[str, dict[str, Any]]
    speed: dict[str, Any] | None
    speed_api: dict[str, Any] | None = None

    @property
    def eval_id(self) -> str:
        return str(self.metrics["eval_id"])

    @property
    def case(self) -> str:
        return str(self.metrics["case"])

    @property
    def engine(self) -> str:
        return str(self.metrics["engine"])

    @property
    def model(self) -> str:
        return str(self.metrics["model"])

    @property
    def eval_sha256(self) -> str:
        return str(self.metrics["eval_sha256"])


def load_predictions_map(path: Path) -> dict[str, dict[str, Any]]:
    if not path.is_file():
        return {}
    out: dict[str, dict[str, Any]] = {}
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if isinstance(rec.get("id"), str):
                out[rec["id"]] = rec
    return out


def discover_runs(results_dir: Path) -> list[EvalRun]:
    runs: list[EvalRun] = []
    if not results_dir.is_dir():
        return runs
    for metrics_file in sorted(results_dir.glob("*/metrics.json")):
        run_dir = metrics_file.parent
        metrics = json.loads(metrics_file.read_text(encoding="utf-8"))
        preds = load_predictions_map(run_dir / "predictions.jsonl")
        speed_file = run_dir / "speed.json"
        speed = json.loads(speed_file.read_text(encoding="utf-8")) if speed_file.is_file() else None
        speed_api_file = run_dir / "speed_api.json"
        speed_api = json.loads(speed_api_file.read_text(encoding="utf-8")) if speed_api_file.is_file() else None
        runs.append(EvalRun(dir_path=run_dir, metrics=metrics, predictions=preds, speed=speed, speed_api=speed_api))

    case_order = {"B0": 0, "F1": 1, "B0L": 2, "F2L": 3}
    runs.sort(key=lambda r: (case_order.get(r.case, 99), r.eval_id))
    return runs


def compute_flips(base: EvalRun, ft: EvalRun) -> dict[str, int] | None:
    if not base.predictions or not ft.predictions:
        return None
    common_ids = sorted(set(base.predictions.keys()) & set(ft.predictions.keys()))
    if not common_ids:
        return None
    wrong_to_right = 0
    right_to_wrong = 0
    both_right = 0
    both_wrong = 0
    for rid in common_ids:
        b_ok = bool(base.predictions[rid].get("correct"))
        f_ok = bool(ft.predictions[rid].get("correct"))
        if not b_ok and f_ok:
            wrong_to_right += 1
        elif b_ok and not f_ok:
            right_to_wrong += 1
        elif b_ok and f_ok:
            both_right += 1
        else:
            both_wrong += 1
    return {
        "common": len(common_ids),
        "wrong_to_right": wrong_to_right,
        "right_to_wrong": right_to_wrong,
        "net_gain": wrong_to_right - right_to_wrong,
        "both_right": both_right,
        "both_wrong": both_wrong,
    }


def find_comparable_pairs(runs: list[EvalRun]) -> list[tuple[EvalRun, EvalRun]]:
    """Pair base vs fine-tuned runs ONLY when engine AND eval_sha256 match (INTERFACE.md I6)."""
    base_cases = {"polystrata": "B0", "llamacpp": "B0L"}
    ft_cases = {"polystrata": "F1", "llamacpp": "F2L"}

    pairs: list[tuple[EvalRun, EvalRun]] = []
    for engine, base_case in base_cases.items():
        ft_case = ft_cases[engine]
        bases = [r for r in runs if r.engine == engine and r.case == base_case]
        fts = [r for r in runs if r.engine == engine and r.case == ft_case]
        for b in bases:
            for f in fts:
                if b.eval_sha256 == f.eval_sha256:
                    pairs.append((b, f))
    return pairs


def _fmt_pct(val: float) -> str:
    return f"{val * 100:.2f}%"


def _fmt_pp(delta: float) -> str:
    sign = "+" if delta >= 0 else ""
    return f"{sign}{delta * 100:.2f} pp"


def _fmt_ms(val: float | None) -> str:
    if val is None:
        return "-"
    return f"{val:.1f}"


def _fmt_num(val: Any, suffix: str = "") -> str:
    if val is None:
        return "-"
    if isinstance(val, float):
        return f"{val:.2f}{suffix}"
    return f"{val}{suffix}"


def _summarize_speed_runs(speed: dict[str, Any]) -> list[dict[str, Any]]:
    raw_runs = speed.get("runs")
    if not isinstance(raw_runs, list):
        return []
    return [r for r in raw_runs if isinstance(r, dict)]


def render_compare_markdown(runs: list[EvalRun]) -> str:
    now_str = dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")
    lines: list[str] = [
        "# Evaluation & Speed Comparison (COMPARE)",
        "",
        f"Generated: `{now_str}`",
        "",
    ]

    if not runs:
        lines.append("No `results/*/metrics.json` files found yet.")
        lines.append("")
        return "\n".join(lines)

    # 1. Overview table (all runs, no cross-engine delta)
    lines.extend(
        [
            "## 1. All Evaluation Runs",
            "",
            "| eval_id | case | engine | model | n | accuracy | valid_rate | p50 (ms) | p95 (ms) | eval_sha256 |",
            "|---|---|---|---|---:|---:|---:|---:|---:|---|",
        ]
    )
    for r in runs:
        m = r.metrics
        lines.append(
            f"| `{r.eval_id}` | {r.case} | {r.engine} | `{r.model}` | {m['n']} | "
            f"{_fmt_pct(float(m['accuracy']))} | {_fmt_pct(float(m['valid_rate']))} | "
            f"{_fmt_ms(float(m['latency_ms_p50']))} | {_fmt_ms(float(m['latency_ms_p95']))} | "
            f"`{r.eval_sha256[:12]}` |"
        )
    lines.append("")

    # 2. Same-engine, same-eval_sha256 before/after comparison
    lines.extend(
        [
            "## 2. Before vs After Comparison (Same Engine & Same `eval_sha256` Only)",
            "",
        ]
    )
    pairs = find_comparable_pairs(runs)
    if not pairs:
        lines.append(
            "_No comparable same-engine, same-`eval_sha256` base↔fine-tuned pair found yet "
            "(requires `B0`+`F1` on `polystrata` or `B0L`+`F2L` on `llamacpp`)._"
        )
        lines.append("")
    else:
        lines.extend(
            [
                "| Engine | Pair | Base Acc | FT Acc | Δ Acc | Base Valid | FT Valid | Δ Valid | Base p50/p95 (ms) | FT p50/p95 (ms) | Flips (W→R / R→W / Net) |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for b, f in pairs:
            bm, fm = b.metrics, f.metrics
            d_acc = float(fm["accuracy"]) - float(bm["accuracy"])
            d_val = float(fm["valid_rate"]) - float(bm["valid_rate"])
            flips = compute_flips(b, f)
            if flips is not None:
                net = flips["net_gain"]
                net_str = f"+{net}" if net >= 0 else str(net)
                flip_str = f"{flips['wrong_to_right']} / {flips['right_to_wrong']} / {net_str}"
            else:
                flip_str = "-"
            lines.append(
                f"| {b.engine} | `{b.case}` → `{f.case}` (`{f.model}`) | "
                f"{_fmt_pct(float(bm['accuracy']))} | {_fmt_pct(float(fm['accuracy']))} | {_fmt_pp(d_acc)} | "
                f"{_fmt_pct(float(bm['valid_rate']))} | {_fmt_pct(float(fm['valid_rate']))} | {_fmt_pp(d_val)} | "
                f"{_fmt_ms(float(bm['latency_ms_p50']))} / {_fmt_ms(float(bm['latency_ms_p95']))} | "
                f"{_fmt_ms(float(fm['latency_ms_p50']))} / {_fmt_ms(float(fm['latency_ms_p95']))} | "
                f"{flip_str} |"
            )
        lines.append("")
        if any(b.engine == "llamacpp" for b, _ in pairs):
            lines.append(
                "> 측정 조건: `B0L`과 `F2L` 모두 2026-12-21 새벽 데스크톱 앱을 닫은 상태(가용 RAM ~19–20.5 GiB)에서 측정했습니다."
            )
            lines.append("")

    # Explicit note if multiple engines or eval_sha256 exist
    engines = sorted({r.engine for r in runs})
    shas = sorted({r.eval_sha256 for r in runs})
    if len(engines) > 1:
        lines.append(
            f"> Note: Multiple engines present ({', '.join(engines)}). "
            "Per `docs/INTERFACE.md` I6, accuracy deltas are never calculated across different engines."
        )
        lines.append("")
    if len(shas) > 1:
        lines.append(
            f"> Warning: Multiple `eval_sha256` values present ({', '.join(s[:12] for s in shas)}). "
            "Only runs sharing the exact same `eval_sha256` are paired above."
        )
        lines.append("")

    # 3. Speed metrics (PolyStrata rows only per docs/TASKS.md A6)
    poly_speed_runs = [r for r in runs if r.engine == "polystrata" and r.speed is not None]
    api_speed_runs = [r for r in runs if r.speed_api is not None]
    has_both_engines_api = (
        any(r.engine == "polystrata" for r in api_speed_runs)
        and any(r.engine == "llamacpp" for r in api_speed_runs)
    )
    lines.extend(["## 3. PolyStrata Speed & Memory (`speed.json`)", ""])
    if not poly_speed_runs:
        lines.append("_No PolyStrata `speed.json` files found yet._")
        lines.append("")
    else:
        poly_cond_note = (
            "> 측정 조건 (R24): 데스크톱 앱을 닫은 상태(가용 RAM ≥ 19 GiB)에서 측정했습니다."
            if has_both_engines_api
            else "> 측정 조건 (R09): 데스크톱 앱이 열린 상태에서 측정된 **작업 중 측정 (하한)** 수치입니다."
        )
        lines.extend(
            [
                poly_cond_note,
                "",
                "| eval_id | prompt | tokens in | out | TTFT (s) | prefill (tok/s) | decode (tok/s) | cache hit | MTP acc | peak VRAM (GiB) | peak RAM (GiB) |",
                "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for r in poly_speed_runs:
            assert r.speed is not None
            for sr in _summarize_speed_runs(r.speed):
                cache = sr.get("cache_hit_rate")
                cache_str = f"{cache * 100:.1f}%" if isinstance(cache, (int, float)) and cache <= 1.0 else _fmt_num(cache)
                mtp = sr.get("mtp_acceptance")
                mtp_str = f"{mtp * 100:.1f}%" if isinstance(mtp, (int, float)) and mtp <= 1.0 else _fmt_num(mtp)
                lines.append(
                    f"| `{r.eval_id}` | {sr.get('prompt', '-')} | "
                    f"{sr.get('prompt_tokens', '-') if sr.get('prompt_tokens') is not None else '-'} | "
                    f"{sr.get('output_tokens', '-') if sr.get('output_tokens') is not None else '-'} | "
                    f"{_fmt_num(sr.get('ttft_s'))} | {_fmt_num(sr.get('prefill_tok_s'))} | "
                    f"{_fmt_num(sr.get('decode_tok_s'))} | {cache_str} | {mtp_str} | "
                    f"{_fmt_num(sr.get('vram_peak_gib'))} | {_fmt_num(sr.get('ram_peak_gib'))} |"
                )
        lines.append("")

    # 3b. Cross-engine API speed & 385-row latency (same idle condition, no cross-engine accuracy delta)
    if api_speed_runs:
        lines.extend(["## 4. API Speed & 385-Row Latency (`speed_api.json`)", ""])
        if has_both_engines_api:
            lines.append(
                "> 측정 조건 (R24): 두 엔진 모두 데스크톱 앱을 닫은 상태(가용 RAM ≥ 19 GiB)에서 동일 API 설정(`max_tokens=128, warmup=1, repeats=2`)으로 측정했습니다. (I6: 엔진이 다른 정확도 차이는 계산하지 않습니다.)"
            )
            lines.append("")
        lines.extend(
            [
                "| eval_id | engine | 385-row p50 (ms) | 385-row p95 (ms) | API TTFT p50 (ms) | API TTFT p95 (ms) | API decode mean (tok/s) | API peak VRAM (GiB) |",
                "|---|---|---:|---:|---:|---:|---:|---:|",
            ]
        )
        for r in api_speed_runs:
            assert r.speed_api is not None
            s = r.speed_api.get("summary") or {}
            m = r.metrics
            lines.append(
                f"| `{r.eval_id}` | {r.engine} | "
                f"{_fmt_ms(float(m['latency_ms_p50']))} | {_fmt_ms(float(m['latency_ms_p95']))} | "
                f"{_fmt_ms(s.get('ttft_ms_p50'))} | {_fmt_ms(s.get('ttft_ms_p95'))} | "
                f"{_fmt_num(s.get('decode_tok_s_mean'))} | {_fmt_num(s.get('vram_peak_gib'))} |"
            )
        lines.append("")

    # 4/5. Server args record for reproducibility
    meta_section = "## 5. Run Metadata" if api_speed_runs else "## 4. Run Metadata"
    lines.extend([meta_section, ""])
    for r in runs:
        m = r.metrics
        lines.append(f"- **`{r.eval_id}`**: `eval_sha256={r.eval_sha256}`, `server_args={m.get('server_args', '')!r}`")
    lines.append("")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Generate results/COMPARE.md from results/*/metrics.json")
    ap.add_argument("--results-dir", default="results")
    ap.add_argument("--out", default="results/COMPARE.md")
    args = ap.parse_args(argv)

    runs = discover_runs(Path(args.results_dir))
    md = render_compare_markdown(runs)
    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8", newline="\n")
    print(f"Wrote {out_path} ({len(runs)} run(s))")
    return 0


if __name__ == "__main__":
    sys.exit(main())
