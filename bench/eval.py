"""Evaluation harness for banking77 intent classification (docs/TASKS.md A2, docs/INTERFACE.md I5/I6)."""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

from bench.client import chat_completion, resolve_model
from bench.manifest import read_local_env, sha256_file

THINK_BLOCK_RE = re.compile(r"<think>.*?</think>", flags=re.DOTALL)
REPO_ROOT = Path(__file__).resolve().parents[1]


def sanitize_server_args(
    server_args: str,
    *,
    gguf_dir: str | None = None,
    repo_root: Path | None = None,
    local_env_path: Path | None = None,
) -> str:
    """Replace absolute model/repo paths with portable placeholders (INTERFACE.md I6 / R07)."""
    if not server_args:
        return ""
    resolved_gguf_dir = gguf_dir
    if resolved_gguf_dir is None:
        env_file = local_env_path or (REPO_ROOT / "configs" / "local.env")
        if env_file.is_file():
            try:
                resolved_gguf_dir = read_local_env(env_file).get("QWEN4_GGUF_DIR") or None
            except OSError:
                resolved_gguf_dir = None

    root = (repo_root or REPO_ROOT).resolve()
    replacements: list[tuple[str, str]] = []
    if resolved_gguf_dir:
        g_norm = resolved_gguf_dir.strip().rstrip("/\\")
        if g_norm:
            replacements.append((g_norm.replace("/", "\\"), "<QWEN4_GGUF_DIR>"))
            replacements.append((g_norm.replace("\\", "/"), "<QWEN4_GGUF_DIR>"))

    root_str = str(root).rstrip("/\\")
    replacements.append((root_str.replace("/", "\\") + "\\", ""))
    replacements.append((root_str.replace("\\", "/") + "/", ""))
    replacements.append((root_str.replace("/", "\\"), "."))
    replacements.append((root_str.replace("\\", "/"), "."))

    # Replace longest prefixes first, case-insensitively (Windows paths)
    replacements.sort(key=lambda kv: len(kv[0]), reverse=True)
    tokens = server_args.split()
    cleaned: list[str] = []
    for tok in tokens:
        new_tok = tok
        for prefix, repl in replacements:
            if not prefix:
                continue
            pattern = re.compile(re.escape(prefix), flags=re.IGNORECASE)
            if pattern.search(new_tok):
                new_tok = pattern.sub(repl, new_tok).replace("\\", "/")
                break
        cleaned.append(new_tok)
    return " ".join(cleaned)


def strip_think(text: str) -> str:
    """Remove <think>...</think> blocks and strip surrounding whitespace (INTERFACE.md I5)."""
    if not isinstance(text, str):
        raise TypeError(f"Expected str content, got {type(text).__name__}")
    return THINK_BLOCK_RE.sub("", text).strip()


def score_prediction(raw_content: str, gold_label: str, valid_labels: set[str]) -> tuple[str, bool, bool]:
    """Score one prediction strictly per INTERFACE.md I5 (no case or quote normalization)."""
    prediction = strip_think(raw_content)
    correct = prediction == gold_label
    valid = prediction in valid_labels
    return prediction, correct, valid


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    if len(s) == 1:
        return round(s[0], 3)
    k = (len(s) - 1) * (p / 100.0)
    lo = math.floor(k)
    hi = math.ceil(k)
    if lo == hi:
        return round(s[int(k)], 3)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 3)


def load_labels(path: Path) -> list[str]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list) or not data or not all(isinstance(x, str) and x for x in data):
        raise ValueError(f"labels.json must be a non-empty list of strings: {path}")
    return data


def load_eval_rows(path: Path, valid_labels: set[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8") as f:
        for line_no, raw in enumerate(f, start=1):
            line = raw.strip()
            if not line:
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError(f"{path}:{line_no}: row must be a JSON object")
            rid = row.get("id")
            label = row.get("label")
            messages = row.get("messages")
            if not isinstance(rid, str) or not rid:
                raise ValueError(f"{path}:{line_no}: missing string 'id'")
            if rid in seen_ids:
                raise ValueError(f"{path}:{line_no}: duplicate id {rid!r}")
            seen_ids.add(rid)
            if not isinstance(label, str) or label not in valid_labels:
                raise ValueError(f"{path}:{line_no}: label {label!r} not in labels.json")
            if not isinstance(messages, list) or not messages:
                raise ValueError(f"{path}:{line_no}: 'messages' must be a non-empty list")
            for msg in messages:
                if not isinstance(msg, dict) or msg.get("role") == "assistant":
                    raise ValueError(f"{path}:{line_no}: eval messages must not contain assistant role")
            rows.append(row)
    if not rows:
        raise ValueError(f"Eval dataset is empty: {path}")
    return rows


def load_existing_predictions(path: Path) -> dict[str, dict[str, Any]]:
    done: dict[str, dict[str, Any]] = {}
    if not path.is_file():
        return done
    with path.open("r", encoding="utf-8") as f:
        for line_no, raw in enumerate(f, start=1):
            line = raw.strip()
            if not line:
                continue
            rec = json.loads(line)
            rid = rec.get("id")
            if not isinstance(rid, str) or not rid:
                raise ValueError(f"{path}:{line_no}: invalid existing prediction row (missing id)")
            if rid in done:
                raise ValueError(f"{path}:{line_no}: duplicate id {rid!r} already in predictions.jsonl")
            done[rid] = rec
    return done


def _default_server_args(cli_value: str | None) -> str:
    if cli_value is not None:
        return cli_value
    args_file = Path(".locks/server.args")
    if args_file.is_file():
        return args_file.read_text(encoding="utf-8").strip()
    return ""


def run_eval(
    *,
    base_url: str,
    eval_path: Path,
    labels_path: Path,
    out_dir: Path,
    case: str,
    engine: str,
    model: str,
    api_model: str | None = None,
    server_args: str = "",
    temperature: float = 0.0,
    max_tokens: int = 32,
    thinking_field: str = "chat_template_kwargs",
    api_key: str = "",
    timeout: float = 120.0,
    limit: int | None = None,
) -> dict[str, Any]:
    labels_list = load_labels(labels_path)
    valid_labels = set(labels_list)
    rows = load_eval_rows(eval_path, valid_labels)

    eval_id = f"{case}-{engine}-{model}"
    if out_dir.name != eval_id:
        raise ValueError(
            f"--out directory name {out_dir.name!r} must match eval_id {eval_id!r} (INTERFACE.md I6 / R08)"
        )
    if limit is not None:
        if limit < 1:
            raise ValueError("--limit must be >= 1")
        results_root = (REPO_ROOT / "results").resolve()
        out_resolved = out_dir.resolve()
        if out_resolved == results_root or results_root in out_resolved.parents:
            raise ValueError(
                f"--limit runs cannot write under results/ ({out_dir}); use outputs/ instead (INTERFACE.md I6 / R08)"
            )
        rows = rows[:limit]

    eval_sha = sha256_file(eval_path)
    out_dir.mkdir(parents=True, exist_ok=True)
    pred_path = out_dir / "predictions.jsonl"
    metrics_path = out_dir / "metrics.json"

    # Guard against resuming into a directory created for a different eval.jsonl
    if metrics_path.is_file():
        prev_metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
        prev_sha = prev_metrics.get("eval_sha256")
        if prev_sha and prev_sha != eval_sha:
            raise ValueError(
                f"Existing {metrics_path} has eval_sha256={prev_sha}, refusing to mix with {eval_sha}"
            )

    existing = load_existing_predictions(pred_path)
    target_ids = {r["id"] for r in rows}
    unexpected_ids = set(existing.keys()) - target_ids
    if unexpected_ids:
        raise ValueError(
            f"Existing {pred_path} contains {len(unexpected_ids)} id(s) not in {eval_path}; refusing to mix runs"
        )

    pending = [r for r in rows if r["id"] not in existing]
    if pending:
        resolved_api_model = resolve_model(base_url, model=api_model, api_key=api_key, timeout=min(timeout, 15.0))
        with pred_path.open("a", encoding="utf-8", newline="\n") as out_f:
            for row in pending:
                resp = chat_completion(
                    base_url,
                    row["messages"],
                    model=resolved_api_model,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    disable_thinking=True,
                    thinking_field=thinking_field,
                    api_key=api_key,
                    timeout=timeout,
                )
                pred, correct, valid = score_prediction(resp.content, row["label"], valid_labels)
                record = {
                    "id": row["id"],
                    "label": row["label"],
                    "prediction": pred,
                    "correct": correct,
                    "valid": valid,
                    "latency_ms": resp.latency_ms,
                }
                out_f.write(json.dumps(record, ensure_ascii=False) + "\n")
                out_f.flush()
                existing[row["id"]] = record

    ordered_records = [existing[r["id"]] for r in rows]
    n = len(ordered_records)
    correct_count = sum(1 for r in ordered_records if r["correct"])
    valid_count = sum(1 for r in ordered_records if r["valid"])
    latencies = [float(r["latency_ms"]) for r in ordered_records]

    request_meta: dict[str, Any] = {
        "temperature": int(temperature) if float(temperature).is_integer() else temperature,
        "max_tokens": max_tokens,
    }
    if thinking_field == "chat_template_kwargs":
        request_meta["chat_template_kwargs"] = {"enable_thinking": False}
    elif thinking_field == "reasoning_effort":
        request_meta["reasoning_effort"] = "off"

    metrics: dict[str, Any] = {
        "eval_id": eval_id,
        "case": case,
        "engine": engine,
        "model": model,
        "n": n,
        "accuracy": round(correct_count / n, 6) if n else 0.0,
        "valid_rate": round(valid_count / n, 6) if n else 0.0,
        "latency_ms_p50": percentile(latencies, 50),
        "latency_ms_p95": percentile(latencies, 95),
        "eval_sha256": eval_sha,
        "request": request_meta,
        "server_args": sanitize_server_args(server_args),
        "created_at": dt.datetime.now(dt.timezone.utc).astimezone().isoformat(),
    }

    tmp_metrics = metrics_path.with_suffix(".json.tmp")
    tmp_metrics.write_text(json.dumps(metrics, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp_metrics, metrics_path)
    return metrics


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Run banking77 evaluation against an OpenAI-compatible server")
    ap.add_argument("--base-url", required=True, help="e.g. http://127.0.0.1:8080/v1")
    ap.add_argument("--eval", dest="eval_path", required=True, help="Path to eval.jsonl")
    ap.add_argument("--labels", dest="labels_path", required=True, help="Path to labels.json")
    ap.add_argument("--out", dest="out_dir", required=True, help="Output directory (results/<eval_id>)")
    ap.add_argument("--case", required=True, choices=["B0", "F1", "B0L", "F2L"])
    ap.add_argument("--engine", required=True, choices=["polystrata", "llamacpp"])
    ap.add_argument("--model", required=True, help="'base' or training run_id")
    ap.add_argument("--api-model", default=None, help="Explicit model ID sent in API payload (default: /v1/models)")
    ap.add_argument("--server-args", default=None, help="Server CLI args string recorded in metrics.json")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--max-tokens", type=int, default=32)
    ap.add_argument(
        "--thinking-field",
        choices=["chat_template_kwargs", "reasoning_effort", "none"],
        default="chat_template_kwargs",
    )
    ap.add_argument("--api-key", default="")
    ap.add_argument("--timeout", type=float, default=120.0)
    ap.add_argument("--limit", type=int, default=None, help="Optional cap on rows (for smoke tests)")
    args = ap.parse_args(argv)

    metrics = run_eval(
        base_url=args.base_url,
        eval_path=Path(args.eval_path),
        labels_path=Path(args.labels_path),
        out_dir=Path(args.out_dir),
        case=args.case,
        engine=args.engine,
        model=args.model,
        api_model=args.api_model,
        server_args=_default_server_args(args.server_args),
        temperature=args.temperature,
        max_tokens=args.max_tokens,
        thinking_field=args.thinking_field,
        api_key=args.api_key,
        timeout=args.timeout,
        limit=args.limit,
    )

    print(
        f"[{metrics['eval_id']}] n={metrics['n']} accuracy={metrics['accuracy']:.4f} "
        f"valid_rate={metrics['valid_rate']:.4f} p50={metrics['latency_ms_p50']}ms p95={metrics['latency_ms_p95']}ms"
    )
    # Show up to 5 wrong predictions for status report (docs/handoff/antigravity.md)
    pred_path = Path(args.out_dir) / "predictions.jsonl"
    errors: list[dict[str, Any]] = []
    with pred_path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rec = json.loads(line)
            if not rec.get("correct"):
                errors.append(rec)
                if len(errors) >= 5:
                    break
    if errors:
        print("Sample errors (up to 5):")
        for e in errors:
            print(f"  - {e['id']}: gold={e['label']!r} pred={e['prediction']!r}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
