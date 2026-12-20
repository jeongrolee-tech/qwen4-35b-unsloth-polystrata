"""Tests for bench/compare.py (docs/TASKS.md A6, INTERFACE.md I6)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from bench.compare import compute_flips, discover_runs, find_comparable_pairs, render_compare_markdown


def _write_run(
    root: Path,
    eval_id: str,
    *,
    case: str,
    engine: str,
    model: str,
    eval_sha: str,
    preds: list[tuple[str, bool, bool]],
    speed: dict | None = None,
) -> None:
    d = root / eval_id
    d.mkdir(parents=True, exist_ok=True)
    n = len(preds)
    acc = sum(1 for _, ok, _ in preds if ok) / n
    valid = sum(1 for _, _, v in preds if v) / n
    metrics = {
        "eval_id": eval_id,
        "case": case,
        "engine": engine,
        "model": model,
        "n": n,
        "accuracy": round(acc, 6),
        "valid_rate": round(valid, 6),
        "latency_ms_p50": 100.0 if case.startswith("B") else 105.0,
        "latency_ms_p95": 150.0 if case.startswith("B") else 160.0,
        "eval_sha256": eval_sha,
        "request": {"temperature": 0, "max_tokens": 32, "chat_template_kwargs": {"enable_thinking": False}},
        "server_args": "--max-context 8192",
        "created_at": "2026-12-20T18:00:00+09:00",
    }
    (d / "metrics.json").write_text(json.dumps(metrics), encoding="utf-8")
    with (d / "predictions.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for rid, ok, v in preds:
            f.write(
                json.dumps(
                    {
                        "id": rid,
                        "label": "a",
                        "prediction": "a" if ok else ("b" if v else "bad"),
                        "correct": ok,
                        "valid": v,
                        "latency_ms": 100.0,
                    }
                )
                + "\n"
            )
    if speed is not None:
        (d / "speed.json").write_text(json.dumps(speed), encoding="utf-8")


class TestCompareReport(unittest.TestCase):
    def test_same_engine_pair_and_flips_and_polystrata_speed(self) -> None:
        sha = "a" * 64
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_run(
                root,
                "B0-polystrata-base",
                case="B0",
                engine="polystrata",
                model="base",
                eval_sha=sha,
                preds=[("e0", True, True), ("e1", False, True), ("e2", False, False), ("e3", True, True)],
                speed={
                    "model": "qwen4-base",
                    "runs": [
                        {
                            "prompt": "short",
                            "prompt_tokens": 25,
                            "output_tokens": 256,
                            "ttft_s": 0.18,
                            "prefill_tok_s": 420.0,
                            "decode_tok_s": 64.2,
                            "cache_hit_rate": 0.85,
                            "mtp_acceptance": 0.72,
                            "vram_peak_gib": 5.98,
                            "ram_peak_gib": 26.4,
                        }
                    ],
                },
            )
            _write_run(
                root,
                "F1-polystrata-20261220-1530-b77-r16",
                case="F1",
                engine="polystrata",
                model="20261220-1530-b77-r16",
                eval_sha=sha,
                preds=[("e0", True, True), ("e1", True, True), ("e2", True, True), ("e3", False, True)],
                speed={
                    "model": "qwen4-ft",
                    "runs": [
                        {
                            "prompt": "short",
                            "prompt_tokens": 25,
                            "output_tokens": 256,
                            "ttft_s": 0.19,
                            "prefill_tok_s": 415.0,
                            "decode_tok_s": 63.5,
                            "cache_hit_rate": 0.84,
                            "mtp_acceptance": 0.70,
                            "vram_peak_gib": 6.01,
                            "ram_peak_gib": 26.5,
                        }
                    ],
                },
            )
            # Also add a llama.cpp run with speed.json to verify llama.cpp is NOT in PolyStrata speed table
            # and NOT paired with polystrata B0
            _write_run(
                root,
                "F2L-llamacpp-20261220-1530-b77-r16",
                case="F2L",
                engine="llamacpp",
                model="20261220-1530-b77-r16",
                eval_sha=sha,
                preds=[("e0", True, True), ("e1", True, True), ("e2", True, True), ("e3", True, True)],
                speed={"runs": [{"prompt": "short", "decode_tok_s": 12.0}]},
            )

            runs = discover_runs(root)
            self.assertEqual(len(runs), 3)

            pairs = find_comparable_pairs(runs)
            self.assertEqual(len(pairs), 1)
            self.assertEqual((pairs[0][0].case, pairs[0][1].case), ("B0", "F1"))

            flips = compute_flips(pairs[0][0], pairs[0][1])
            assert flips is not None
            self.assertEqual(flips["wrong_to_right"], 2)  # e1, e2
            self.assertEqual(flips["right_to_wrong"], 1)  # e3
            self.assertEqual(flips["net_gain"], 1)

            md = render_compare_markdown(runs)
            self.assertIn("+25.00 pp", md)
            self.assertIn("2 / 1 / +1", md)
            self.assertIn("64.20", md)
            self.assertIn("F2L-llamacpp-20261220-1530-b77-r16", md)
            # llama.cpp speed must NOT appear in Section 3 (PolyStrata Speed & Memory)
            sec3 = md.split("## 3. PolyStrata Speed & Memory")[1].split("## 4. Run Metadata")[0]
            self.assertNotIn("F2L-llamacpp", sec3)
            self.assertIn("accuracy deltas are never calculated across different engines", md)

    def test_mismatched_eval_sha256_not_paired(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write_run(
                root,
                "B0-polystrata-base",
                case="B0",
                engine="polystrata",
                model="base",
                eval_sha="1" * 64,
                preds=[("e0", True, True)],
            )
            _write_run(
                root,
                "F1-polystrata-20261220-1530-b77-r16",
                case="F1",
                engine="polystrata",
                model="20261220-1530-b77-r16",
                eval_sha="2" * 64,
                preds=[("e0", True, True)],
            )
            runs = discover_runs(root)
            self.assertEqual(find_comparable_pairs(runs), [])


if __name__ == "__main__":
    unittest.main()
