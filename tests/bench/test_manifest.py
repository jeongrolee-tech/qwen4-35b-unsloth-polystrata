"""Tests for bench/manifest.py (INTERFACE.md I4 consumer verification)."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

from bench.manifest import read_local_env, sha256_file, validate_manifest_schema, verify_run_manifest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCHEMA_PATH = REPO_ROOT / "contracts" / "run_manifest.schema.json"
EXAMPLE_MANIFEST_PATH = REPO_ROOT / "contracts" / "examples" / "run_manifest.example.json"
SAMPLE_EVAL = REPO_ROOT / "contracts" / "examples" / "eval.sample.jsonl"


class TestManifestValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.example = json.loads(EXAMPLE_MANIFEST_PATH.read_text(encoding="utf-8"))

    def test_example_manifest_passes_schema(self) -> None:
        self.assertEqual(validate_manifest_schema(self.example, schema_path=SCHEMA_PATH), [])

    def test_merged_gguf_null_allowed_by_schema(self) -> None:
        m = copy.deepcopy(self.example)
        m["outputs"]["merged_gguf"] = None
        self.assertEqual(validate_manifest_schema(m, schema_path=SCHEMA_PATH), [])

    def test_rejects_bad_paths_and_missing_fields(self) -> None:
        # Windows drive absolute path
        m1 = copy.deepcopy(self.example)
        m1["outputs"]["adapter_gguf"] = "C:/abs/lora.gguf"
        self.assertTrue(validate_manifest_schema(m1, schema_path=SCHEMA_PATH))

        # Backslash relative path
        m2 = copy.deepcopy(self.example)
        m2["outputs"]["adapter_gguf"] = r"adapter_gguf\lora.gguf"
        self.assertTrue(validate_manifest_schema(m2, schema_path=SCHEMA_PATH))

        # Missing required field
        m3 = copy.deepcopy(self.example)
        del m3["dataset"]
        self.assertTrue(validate_manifest_schema(m3, schema_path=SCHEMA_PATH))

    def test_consumer_identity_checks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            gguf_dir = root / "models"
            gguf_dir.mkdir()
            shard1_name = "Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf"
            shard1 = gguf_dir / shard1_name
            shard1.write_bytes(b"GGUF-mock-bytes-12345")

            local_env = root / "local.env"
            local_env.write_text(
                f"QWEN4_GGUF_DIR={gguf_dir.as_posix()}\n"
                f"QWEN4_GGUF_SHARD1={shard1_name}\n"
                "QWEN4_QUANT=UD-Q4_K_XL\n",
                encoding="utf-8",
            )

            run_dir = root / "run1"
            (run_dir / "adapter").mkdir(parents=True)
            (run_dir / "adapter_gguf").mkdir(parents=True)
            (run_dir / "merged_gguf").mkdir(parents=True)
            (run_dir / "adapter_gguf" / "qwen4-b77-lora-q8_0.gguf").write_bytes(b"lora")
            (run_dir / "merged_gguf" / "Qwen4-35B-A3B-b77-UD-Q4_K_XL.gguf").write_bytes(b"merged")

            m = copy.deepcopy(self.example)
            m["base_model"]["shard1_size_bytes"] = shard1.stat().st_size
            m["dataset"]["eval_sha256"] = sha256_file(SAMPLE_EVAL)
            (run_dir / "manifest.json").write_text(json.dumps(m), encoding="utf-8")

            res = verify_run_manifest(
                run_dir,
                local_env_path=local_env,
                eval_path=SAMPLE_EVAL,
                schema_path=SCHEMA_PATH,
                require_merged=True,
            )
            self.assertEqual(res["run_id"], m["run_id"])
            self.assertTrue(Path(res["merged_gguf_path"]).is_file())

            # Mismatched shard1 size must fail
            m_bad_size = copy.deepcopy(m)
            m_bad_size["base_model"]["shard1_size_bytes"] += 1
            (run_dir / "manifest.json").write_text(json.dumps(m_bad_size), encoding="utf-8")
            with self.assertRaises(ValueError):
                verify_run_manifest(run_dir, local_env_path=local_env, eval_path=SAMPLE_EVAL, schema_path=SCHEMA_PATH)

            # Mismatched eval_sha256 must fail
            m_bad_sha = copy.deepcopy(m)
            m_bad_sha["dataset"]["eval_sha256"] = "0" * 64
            (run_dir / "manifest.json").write_text(json.dumps(m_bad_sha), encoding="utf-8")
            with self.assertRaises(ValueError):
                verify_run_manifest(run_dir, local_env_path=local_env, eval_path=SAMPLE_EVAL, schema_path=SCHEMA_PATH)

            # merged_gguf=null with require_merged=True must fail
            m_null = copy.deepcopy(m)
            m_null["outputs"]["merged_gguf"] = None
            (run_dir / "manifest.json").write_text(json.dumps(m_null), encoding="utf-8")
            with self.assertRaises(ValueError):
                verify_run_manifest(
                    run_dir,
                    local_env_path=local_env,
                    eval_path=SAMPLE_EVAL,
                    schema_path=SCHEMA_PATH,
                    require_merged=True,
                )

    def test_read_local_env_handles_utf8_bom(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "local.env"
            p.write_bytes("\ufeffQWEN4_QUANT=UD-Q4_K_XL\nQWEN4_GGUF_DIR=C:/models\n".encode("utf-8"))
            parsed = read_local_env(p)
            self.assertEqual(parsed["QWEN4_QUANT"], "UD-Q4_K_XL")
            self.assertEqual(parsed["QWEN4_GGUF_DIR"], "C:/models")


if __name__ == "__main__":
    unittest.main()
