"""Tests for bench/client.py (streaming TTFT/TPS, determinism) and bench/speed.py."""

from __future__ import annotations

import json
import time
import unittest
from typing import Any, Iterator
from unittest.mock import patch

from bench.client import check_determinism, list_models, stream_chat_completion
from bench.speed import NvidiaSmiSampler, run_api_benchmark


class _FakeJsonResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._bytes = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._bytes

    def __enter__(self) -> "_FakeJsonResponse":
        return self

    def __exit__(self, *args: Any) -> None:
        return None


class _FakeSseResponse:
    def __init__(self, chunks: list[str], first_delay_s: float = 0.015, token_delay_s: float = 0.005) -> None:
        self._chunks = chunks
        self._first_delay_s = first_delay_s
        self._token_delay_s = token_delay_s

    def __iter__(self) -> Iterator[bytes]:
        time.sleep(self._first_delay_s)
        for i, piece in enumerate(self._chunks):
            if i > 0:
                time.sleep(self._token_delay_s)
            evt = {
                "model": "qwen4-mock",
                "choices": [
                    {
                        "index": 0,
                        "delta": {"content": piece},
                        "finish_reason": "stop" if i == len(self._chunks) - 1 else None,
                    }
                ],
            }
            yield f"data: {json.dumps(evt)}\n".encode("utf-8")
            yield b"\n"
        usage_evt = {
            "model": "qwen4-mock",
            "choices": [],
            "usage": {"prompt_tokens": 30, "completion_tokens": len(self._chunks)},
        }
        yield f"data: {json.dumps(usage_evt)}\n".encode("utf-8")
        yield b"data: [DONE]\n"

    def __enter__(self) -> "_FakeSseResponse":
        return self

    def __exit__(self, *args: Any) -> None:
        return None


class TestClientAndSpeed(unittest.TestCase):
    def test_streaming_ttft_and_tps(self) -> None:
        chunks = ["Debit ", "cards ", "draw ", "from ", "checking."]
        captured: list[dict[str, Any]] = []

        def fake_urlopen(req: Any, timeout: float = 120.0) -> Any:
            if req.full_url.endswith("/models"):
                return _FakeJsonResponse({"data": [{"id": "qwen4-mock"}]})
            body = json.loads(req.data.decode("utf-8"))
            captured.append(body)
            return _FakeSseResponse(chunks)

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            self.assertEqual(list_models("http://127.0.0.1:8080/v1"), ["qwen4-mock"])
            m = stream_chat_completion(
                "http://127.0.0.1:8080/v1",
                [{"role": "user", "content": "Compare debit and credit."}],
                max_tokens=32,
            )
            self.assertEqual(m.content, "Debit cards draw from checking.")
            self.assertEqual(m.prompt_tokens, 30)
            self.assertEqual(m.completion_tokens, 5)
            self.assertIsNotNone(m.ttft_ms)
            assert m.ttft_ms is not None
            self.assertGreaterEqual(m.ttft_ms, 8.0)
            self.assertIsNotNone(m.decode_tps)
            assert m.decode_tps is not None
            self.assertGreater(m.decode_tps, 0.0)
            self.assertEqual(captured[-1]["chat_template_kwargs"], {"enable_thinking": False})

    def test_determinism_and_api_benchmark(self) -> None:
        def fake_urlopen(req: Any, timeout: float = 120.0) -> Any:
            if req.full_url.endswith("/models"):
                return _FakeJsonResponse({"data": [{"id": "qwen4-mock"}]})
            body = json.loads(req.data.decode("utf-8"))
            if body.get("stream"):
                return _FakeSseResponse(["a", "b", "c", "d"], first_delay_s=0.01, token_delay_s=0.005)
            return _FakeJsonResponse(
                {
                    "model": "qwen4-mock",
                    "choices": [
                        {"index": 0, "message": {"role": "assistant", "content": "card_arrival"}, "finish_reason": "stop"}
                    ],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 2},
                }
            )

        with patch("urllib.request.urlopen", side_effect=fake_urlopen):
            det = check_determinism(
                "http://127.0.0.1:8080/v1",
                [[{"role": "user", "content": "q1"}], [{"role": "user", "content": "q2"}]],
            )
            self.assertTrue(det["exact_match"])
            self.assertEqual(det["count"], 2)

            report = run_api_benchmark(
                "http://127.0.0.1:8080/v1",
                max_tokens=16,
                prompt_specs=[("short", 100)],
                warmup=1,
                repeats=2,
                sample_vram=False,
            )
            self.assertEqual(report["mode"], "api")
            self.assertEqual(len(report["runs"]), 2)
            self.assertIsNotNone(report["summary"]["ttft_ms_p50"])
            self.assertIsNotNone(report["summary"]["decode_tok_s_mean"])

    def test_nvidia_smi_sampler_thread_join(self) -> None:
        with patch("shutil.which", return_value=None):
            sampler = NvidiaSmiSampler(interval_s=0.01)
            sampler.start()
            self.assertIsNone(sampler.stop_and_peak_gib())


if __name__ == "__main__":
    unittest.main()
