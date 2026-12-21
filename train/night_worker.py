"""Isolated local training worker. Only night.py should start this process."""
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import uuid


def configure(tmp):
    # Unsloth reads these at import time. Fail closed if the checkout is missing.
    from export_only import checkout
    os.environ.update(UNSLOTH_LLAMA_CPP_PATH=str(checkout()), UNSLOTH_AUTO_INSTALL="0")
    # R05: Triton's compiler must see an ASCII relative cache path on Windows.
    venv = Path(".venv-train").resolve()
    os.environ.update(
        TRITON_CACHE_DIR=".venv-train/triton_cache",
        TORCHINDUCTOR_CACHE_DIR=str(venv / "torch_cache"),
        TORCHINDUCTOR_COMPILE_THREADS="1",
        UNSLOTH_COMPILE_LOCATION=str(venv / "unsloth_compiled_cache"),
        UNSLOTH_DISABLE_STATISTICS="1", HF_HOME=str(venv / "hf"),
        TEMP=str(tmp), TMP=str(tmp), TMPDIR=str(tmp))
    tempfile.tempdir = str(tmp)
    original = tempfile.mkdtemp

    def local_tmp(suffix=None, prefix=None, dir=None):
        # Inherit ACLs inside this worker's temp tree (0700 caused WinError 5).
        parent = Path(dir) if dir is not None and not isinstance(dir, bytes) else tmp
        if (any(isinstance(x, bytes) for x in (suffix, prefix, dir))
                or not parent.resolve().is_relative_to(tmp)):
            return original(suffix, prefix, dir)
        path = parent / ((prefix or "tmp") + uuid.uuid4().hex + (suffix or ""))
        path.mkdir()
        return str(path.resolve())

    tempfile.mkdtemp = local_tmp


def main(run, steps, dry):
    token = os.environ["TRAIN_LOCK_TOKEN"]
    if not token.startswith("codex night ") or Path(".locks/gpu.lock").read_text("utf-8") != token:
        raise RuntimeError("GPU lock mismatch")
    tmp = (Path(".venv-train") / ("night-tmp-" + uuid.uuid4().hex)).resolve()
    tmp.mkdir()
    stats = {}
    try:
        configure(tmp)
        if dry:
            with tempfile.TemporaryDirectory() as folder:
                if Path(folder).parent != tmp:
                    raise RuntimeError("R05 temp path mismatch")
            print("R05 temp OK", os.environ["TRITON_CACHE_DIR"])
            print("R20 source", os.environ["UNSLOTH_LLAMA_CPP_PATH"], "auto_install=0")
            return
        import train
        root, base = train.base_model()
        splits, info = train.dataset()
        args = SimpleNamespace(smoke=steps == 5, full_steps=None if steps == 5 else steps,
                               where="local", direct_merge=False)
        train.fit(args, train.settings(), root, base, splits, info, run, stats,
                  bf16=train.native_bf16())
    except Exception as exc:
        stats["error"] = str(exc)
        raise
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
        if not dry:
            (run / "summary.json").write_text(json.dumps(stats, indent=2), "utf-8")


if __name__ == "__main__":
    if sys.argv[3] not in ("dry", "live"):
        raise ValueError("Expected dry or live")
    main(Path(sys.argv[1]), int(sys.argv[2]), sys.argv[3] == "dry")
