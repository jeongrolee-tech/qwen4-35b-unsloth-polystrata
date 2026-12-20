"""Training run manifest consumer verification (docs/INTERFACE.md I4)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

import jsonschema

REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SCHEMA_PATH = REPO_ROOT / "contracts" / "run_manifest.schema.json"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def read_local_env(path: Path) -> dict[str, str]:
    if not path.is_file():
        raise FileNotFoundError(f"local.env not found: {path}")
    out: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8-sig").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip()
        if (v.startswith('"') and v.endswith('"')) or (v.startswith("'") and v.endswith("'")):
            v = v[1:-1]
        out[k] = v
    return out


def validate_manifest_schema(manifest: dict[str, Any], schema_path: Path | None = None) -> list[str]:
    """Validate manifest strictly against contracts/run_manifest.schema.json using jsonschema (R12)."""
    sp = schema_path or DEFAULT_SCHEMA_PATH
    if not sp.is_file():
        raise FileNotFoundError(f"Manifest schema file not found: {sp}")
    schema = json.loads(sp.read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(
        schema, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
    )
    errors: list[str] = []
    for err in sorted(validator.iter_errors(manifest), key=lambda e: list(e.path)):
        loc = ".".join(str(p) for p in err.path) or "<root>"
        errors.append(f"jsonschema[{loc}]: {err.message}")

    # Additional path traversal guard on relative output paths
    outputs = manifest.get("outputs") if isinstance(manifest, dict) else None
    if isinstance(outputs, dict):
        for key in ("adapter_dir", "adapter_gguf", "merged_gguf"):
            val = outputs.get(key)
            if isinstance(val, str) and ".." in Path(val).parts:
                errors.append(f"outputs.{key} must not contain '..': {val!r}")
    return errors


def verify_run_manifest(
    run_dir: Path,
    *,
    local_env_path: Path,
    eval_path: Path,
    schema_path: Path | None = None,
    require_merged: bool = False,
    check_output_files: bool = True,
) -> dict[str, Any]:
    """Run all INTERFACE.md I4 consumer checks and return resolved artifact paths."""
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        raise FileNotFoundError(
            f"Incomplete run: manifest.json not found in {run_dir}. Do NOT consume runs without manifest.json."
        )

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    schema_errors = validate_manifest_schema(manifest, schema_path=schema_path)
    if schema_errors:
        raise ValueError("Manifest schema validation failed:\n- " + "\n- ".join(schema_errors))

    # Consumer check 2: base_model identity matches configs/local.env and local shard1 size
    local_env = read_local_env(local_env_path)
    gguf_dir_str = local_env.get("QWEN4_GGUF_DIR", "")
    shard1_name = local_env.get("QWEN4_GGUF_SHARD1", "")
    local_quant = local_env.get("QWEN4_QUANT", "")
    if not gguf_dir_str or not shard1_name or not local_quant:
        raise ValueError("configs/local.env must define QWEN4_GGUF_DIR, QWEN4_GGUF_SHARD1, and QWEN4_QUANT")

    local_shard1 = Path(gguf_dir_str) / shard1_name
    if not local_shard1.is_file():
        raise FileNotFoundError(f"Local base GGUF shard1 not found: {local_shard1}")
    local_shard1_size = local_shard1.stat().st_size

    bm = manifest["base_model"]
    mismatches: list[str] = []
    if bm["quant"] != local_quant:
        mismatches.append(f"base_model.quant={bm['quant']!r} != local QWEN4_QUANT={local_quant!r}")
    if bm["gguf_shard1"] != shard1_name:
        mismatches.append(f"base_model.gguf_shard1={bm['gguf_shard1']!r} != local QWEN4_GGUF_SHARD1={shard1_name!r}")
    if bm["shard1_size_bytes"] != local_shard1_size:
        mismatches.append(
            f"base_model.shard1_size_bytes={bm['shard1_size_bytes']} != local shard1 size={local_shard1_size}"
        )

    # Consumer check 3: dataset.eval_sha256 matches local eval.jsonl
    if not eval_path.is_file():
        raise FileNotFoundError(f"Eval dataset not found: {eval_path}")
    actual_eval_sha = sha256_file(eval_path)
    if manifest["dataset"]["eval_sha256"] != actual_eval_sha:
        mismatches.append(
            f"dataset.eval_sha256={manifest['dataset']['eval_sha256']} != actual eval.jsonl sha256={actual_eval_sha}"
        )

    if mismatches:
        raise ValueError("Manifest consumer identity check failed:\n- " + "\n- ".join(mismatches))

    out = manifest["outputs"]
    adapter_dir = (run_dir / out["adapter_dir"]).resolve()
    adapter_gguf = (run_dir / out["adapter_gguf"]).resolve()
    merged_gguf = (run_dir / out["merged_gguf"]).resolve() if out["merged_gguf"] is not None else None

    if require_merged and merged_gguf is None:
        raise ValueError("manifest outputs.merged_gguf is null; use llama.cpp fallback (A5) with adapter_gguf")

    if check_output_files:
        if not adapter_dir.exists():
            raise FileNotFoundError(f"outputs.adapter_dir does not exist: {adapter_dir}")
        if not adapter_gguf.is_file():
            raise FileNotFoundError(f"outputs.adapter_gguf does not exist: {adapter_gguf}")
        if merged_gguf is not None and not merged_gguf.is_file():
            raise FileNotFoundError(f"outputs.merged_gguf does not exist: {merged_gguf}")

    return {
        "run_id": manifest["run_id"],
        "eval_sha256": actual_eval_sha,
        "adapter_dir_path": str(adapter_dir),
        "adapter_gguf_path": str(adapter_gguf),
        "merged_gguf_path": str(merged_gguf) if merged_gguf is not None else None,
        "manifest": manifest,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Verify training run manifest (INTERFACE.md I4)")
    ap.add_argument("--run-dir", required=True, help="Path to artifacts/runs/<run_id>")
    ap.add_argument("--local-env", default="configs/local.env")
    ap.add_argument("--eval", dest="eval_path", default="data/processed/eval.jsonl")
    ap.add_argument("--schema", default=str(DEFAULT_SCHEMA_PATH))
    ap.add_argument("--require-merged", action="store_true")
    ap.add_argument("--no-check-files", action="store_true")
    ap.add_argument("--json", action="store_true", help="Emit verified paths as JSON")
    args = ap.parse_args(argv)

    result = verify_run_manifest(
        Path(args.run_dir),
        local_env_path=Path(args.local_env),
        eval_path=Path(args.eval_path),
        schema_path=Path(args.schema) if args.schema else None,
        require_merged=args.require_merged,
        check_output_files=not args.no_check_files,
    )
    if args.json:
        out = {k: v for k, v in result.items() if k != "manifest"}
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"OK: run_id={result['run_id']}")
        print(f"  adapter_gguf: {result['adapter_gguf_path']}")
        print(f"  merged_gguf:  {result['merged_gguf_path']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
