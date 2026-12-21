"""CPU-only tests. Never use the project's actual lock or GPU."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch
from uuid import uuid4

import night


class NightTests(unittest.TestCase):
    def setUp(self):
        self.root = Path("artifacts/runs") / ("test-night-" + uuid4().hex)
        self.root.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.root)
        self.lock = self.root / "lock"
        self.enterContext(patch.object(night, "LOCK", self.lock))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.runner = night.Night(self.root, io.StringIO(), False)
        self.runner.summary["start_ram_mib"] = 16384
        self.enterContext(patch("night.subprocess.run"))
        self.spawn = self.enterContext(patch("night.subprocess.Popen", side_effect=AssertionError))
        self.sample = self.enterContext(patch("night.sample", side_effect=AssertionError))

    def test_g1(self):
        for seconds, steps in [(10, 300), (31, 174), (180, 60)]:
            self.assertEqual(night.g1(night.COUNTS, seconds), steps)
        for seconds in (181, 0, float("nan")):
            with self.assertRaises(ValueError):
                night.g1(night.COUNTS, seconds)
        with self.assertRaises(ValueError):
            night.g1({}, 30)

    def test_metrics(self):
        rows = [dict(step=i, loss=1, seconds=900 if i == 1 else 27) for i in range(1, 6)]
        self.assertEqual(night.metrics(rows, 5)["seconds_per_step"], 27)
        with self.assertRaises(ValueError):
            night.metrics(rows[:-1], 5)
        rows[3]["loss"] = float("nan")
        with self.assertRaises(ValueError):
            night.metrics(rows, 5)

    def test_foreign_lock(self):
        self.lock.write_text("antigravity night", "utf-8")
        self.assertEqual(self.runner.finish(False), 1)
        self.assertEqual(self.lock.read_text("utf-8"), "antigravity night")
        self.assertIn("busy", self.runner.summary["error"])

    def test_low_start(self):
        self.runner.summary["start_ram_mib"] = 16383
        self.assertEqual(self.runner.finish(False), 1)
        self.assertNotIn("lock", self.runner.summary["stages"])

    def test_pressure(self):
        self.sample.side_effect = None
        self.sample.return_value = dict(ram_free_mib=511, gpu_used_mib=125, disk_free_mib=12000)
        self.assertEqual(self.runner.finish(False), 1)
        self.assertIn("Resource protection", self.runner.summary["error"])
        self.assertFalse(self.lock.exists())
        self.spawn.assert_not_called()

    def test_deadline(self):
        night.check_deadline(6 * 3600 - 1)
        with self.assertRaisesRegex(TimeoutError, "Night exceeded 6 hours"):
            night.check_deadline(6 * 3600)
        self.runner.start -= 6 * 3600 + 1
        self.assertEqual(self.runner.finish(False), 1)
        self.assertIn("TimeoutError", self.runner.summary["error"])
        self.assertFalse(self.lock.exists())
        self.spawn.assert_not_called()

    def test_failed_verification(self):
        def fake_child(script, out, steps, *rest):
            if out == "--verify-run":
                raise RuntimeError("failed verification")
            (out / "summary.json").write_text(json.dumps({"tokenizer_counts": night.COUNTS}))
            (out / "train_log.jsonl").write_text("".join(
                json.dumps(dict(step=i, seconds=30, loss=1)) + "\n" for i in range(1, steps+1)))
            if steps > 5:
                (out / "manifest.json").write_text(json.dumps(dict(
                    training=dict(max_steps=steps), outputs=dict(merged_gguf=None, adapter_gguf="a"))))

        with patch.object(self.runner, "child", fake_child):
            self.assertEqual(self.runner.finish(False), 1)
        self.assertTrue((self.root / "manifest.invalid.json").exists())
        self.assertFalse((self.root / "manifest.json").exists())
        self.assertFalse(self.lock.exists())
        self.assertIn("failed verification", self.runner.summary["error"])
