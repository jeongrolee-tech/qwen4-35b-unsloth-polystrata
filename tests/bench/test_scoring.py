"""Unit and mock-HTTP tests for bench/eval.py (docs/TASKS.md A2, INTERFACE.md I5/I6)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from bench.eval import run_eval, sanitize_server_args, score_prediction, strip_think
from bench.manifest import sha256_file

REPO_ROOT = Path(__file__).resolve().parents[2]
SAMPLE_EVAL = REPO_ROOT / "contracts" / "examples" / "eval.sample.jsonl"
SAMPLE_LABELS = REPO_ROOT / "contracts" / "examples" / "labels.sample.json"


class TestScoringRules(unittest.TestCase):
    def test_strip_think_variants(self) -> None:
        self.assertEqual(strip_think("<think></think>card_arrival"), "card_arrival")
        self.assertEqual(strip_think("<think>step 1\nstep 2</think>\n  top_up_failed \n"), "top_up_failed")
        self.assertEqual(strip_think("<think>a</think>foo<think>b</think>"), "foo")
        self.assertEqual(strip_think("  exchange_rate\n"), "exchange_rate")

    def test_exact_match_no_normalization(self) -> None:
        labels = {"card_arrival", "exchange_rate", "lost_or_stolen_card", "top_up_failed"}

        pred, ok, valid = score_prediction("<think>reason</think>lost_or_stolen_card", "lost_or_stolen_card", labels)
        self.assertEqual((pred, ok, valid), ("lost_or_stolen_card", True, True))

        # Case difference is NOT corrected (I5)
        pred, ok, valid = score_prediction("Card_Arrival", "card_arrival", labels)
        self.assertEqual((pred, ok, valid), ("Card_Arrival", False, False))

        # Quotes are NOT stripped (I5)
        pred, ok, valid = score_prediction('"card_arrival"', "card_arrival", labels)
        self.assertEqual((pred, ok, valid), ('"card_arrival"', False, False))

        # Wrong label that is still in labels.json -> valid=True, correct=False
        pred, ok, valid = score_prediction("exchange_rate", "card_arrival", labels)
        self.assertEqual((pred, ok, valid), ("exchange_rate", False, True))


class _FakeHttpResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._bytes = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self) -> "_FakeHttpResponse":
        return self

    def __exit__(self, *args: Any) -> None:
        return None


class TestEvalHarnessResume(unittest.TestCase):
    def test_eval_interrupt_and_resume_no_duplicates(self) -> None:
        responses: list[str | Exception] = [
            "<think></think>lost_or_stolen_card",
            RuntimeError("injected server failure on row 2"),
            "exchange_rate",
            '"card_arrival"',
        ]
        captured_requests: list[dict[str, Any]] = []
        idx = {"n": 0}

        def fake_urlopen(req: Any, timeout: float = 120.0) -> _FakeHttpResponse:
            if req.full_url.endswith("/models"):
                return _FakeHttpResponse({"data": [{"id": "mock-qwen4"}]})
            assert req.full_url.endswith("/chat/completions")
            body = json.loads(req.data.decode("utf-8"))
            captured_requests.append(body)
            item = responses[idx["n"]]
            idx["n"] += 1
            if isinstance(item, Exception):
                raise item
            return _FakeHttpResponse(
                {
                    "id": "chatcmpl-mock",
                    "model": body["model"],
                    "choices": [
                        {"index": 0, "message": {"role": "assistant", "content": item}, "finish_reason": "stop"}
                    ],
                    "usage": {"prompt_tokens": 20, "completion_tokens": 3},
                }
            )

        with patch("urllib.request.urlopen", side_effect=fake_urlopen), tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "B0-polystrata-base"

            # First run fails on row 2 after flushing row 1
            with self.assertRaises(RuntimeError):
                run_eval(
                    base_url="http://127.0.0.1:8080/v1",
                    eval_path=SAMPLE_EVAL,
                    labels_path=SAMPLE_LABELS,
                    out_dir=out_dir,
                    case="B0",
                    engine="polystrata",
                    model="base",
                    server_args="--max-context 8192 --kv q8_0",
                )

            pred_lines_after_crash = (out_dir / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(pred_lines_after_crash), 1)
            self.assertEqual(json.loads(pred_lines_after_crash[0])["id"], "eval-00000")

            # Resume run completes rows 1 and 2 without re-sending row 0
            metrics = run_eval(
                base_url="http://127.0.0.1:8080/v1",
                eval_path=SAMPLE_EVAL,
                labels_path=SAMPLE_LABELS,
                out_dir=out_dir,
                case="B0",
                engine="polystrata",
                model="base",
                server_args="--max-context 8192 --kv q8_0",
            )

            self.assertEqual(len(captured_requests), 4)
            for req in captured_requests:
                self.assertEqual(req["temperature"], 0.0)
                self.assertEqual(req["max_tokens"], 32)
                self.assertIs(req["stream"], False)
                self.assertEqual(req["chat_template_kwargs"], {"enable_thinking": False})

            # Re-running when complete sends 0 new requests and keeps 3 unique rows
            metrics2 = run_eval(
                base_url="http://127.0.0.1:8080/v1",
                eval_path=SAMPLE_EVAL,
                labels_path=SAMPLE_LABELS,
                out_dir=out_dir,
                case="B0",
                engine="polystrata",
                model="base",
                server_args="--max-context 8192 --kv q8_0",
            )
            self.assertEqual(len(captured_requests), 4)

            pred_rows = [
                json.loads(line)
                for line in (out_dir / "predictions.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            self.assertEqual([r["id"] for r in pred_rows], ["eval-00000", "eval-00001", "eval-00002"])
            self.assertEqual(metrics["eval_id"], "B0-polystrata-base")
            self.assertEqual(metrics["n"], 3)
            self.assertAlmostEqual(metrics["accuracy"], 1 / 3, places=5)
            self.assertAlmostEqual(metrics["valid_rate"], 2 / 3, places=5)
            self.assertEqual(metrics["eval_sha256"], sha256_file(SAMPLE_EVAL))
            self.assertEqual(metrics["request"]["chat_template_kwargs"], {"enable_thinking": False})
            self.assertEqual(metrics["server_args"], "--max-context 8192 --kv q8_0")
            self.assertEqual(metrics2["n"], 3)

    def test_sanitize_server_args_replaces_model_and_repo_paths(self) -> None:
        raw = (
            r"--model D:\ExternalModels\UD-Q4_K_XL\Qwen4-00001.gguf "
            + f"--expert-profile {REPO_ROOT}\\third_party\\PolyStrata-data\\profile.txt "
            + "--kv q8_0"
        )
        cleaned = sanitize_server_args(raw, gguf_dir="D:/ExternalModels/UD-Q4_K_XL", repo_root=REPO_ROOT)
        self.assertEqual(
            cleaned,
            "--model <QWEN4_GGUF_DIR>/Qwen4-00001.gguf --expert-profile third_party/PolyStrata-data/profile.txt --kv q8_0",
        )
        self.assertNotIn("ExternalModels", cleaned)

    def test_rejects_mismatched_out_dir_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bad_out = Path(tmp) / "smoke-polystrata-base"
            with self.assertRaises(ValueError):
                run_eval(
                    base_url="http://127.0.0.1:8080/v1",
                    eval_path=SAMPLE_EVAL,
                    labels_path=SAMPLE_LABELS,
                    out_dir=bad_out,
                    case="B0",
                    engine="polystrata",
                    model="base",
                )

    def test_rejects_limit_under_results_dir(self) -> None:
        bad_out = REPO_ROOT / "results" / "B0-polystrata-base"
        with self.assertRaises(ValueError):
            run_eval(
                base_url="http://127.0.0.1:8080/v1",
                eval_path=SAMPLE_EVAL,
                labels_path=SAMPLE_LABELS,
                out_dir=bad_out,
                case="B0",
                engine="polystrata",
                model="base",
                limit=2,
            )


if __name__ == "__main__":
    unittest.main()
