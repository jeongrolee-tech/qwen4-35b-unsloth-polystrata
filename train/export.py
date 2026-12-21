import json
from pathlib import Path
import struct
import time

import jsonschema


def gguf_path(run, directory):
    files = sorted(directory.rglob("*.gguf"))
    if not files:
        raise FileNotFoundError(f"No GGUF in {directory}")
    for path in files:
        with path.open("rb") as f:
            magic, version, tensors, _ = struct.unpack("<4sIQQ", f.read(24))
            if magic != b"GGUF" or version != 3 or not tensors:
                raise ValueError(f"Invalid GGUF: {path}")
        print(path.name, path.stat().st_size, "bytes")
    return files[0].relative_to(run).as_posix()


def publish(run, manifest):
    schema = json.loads(Path("contracts/run_manifest.schema.json").read_text("utf-8"))
    jsonschema.validate(manifest, schema, format_checker=jsonschema.FormatChecker())
    final = run / "manifest.json"
    if final.exists():
        raise FileExistsError(final)
    tmp = run / "manifest.json.tmp"
    with tmp.open("x", encoding="utf-8", newline="\n") as stream:
        json.dump(manifest, stream, indent=2, allow_nan=False)
    tmp.rename(final)


def export_adapter(model, tokenizer, run):
    adapter = run / "adapter"
    if not (adapter / "adapter_model.safetensors").stat().st_size:
        raise ValueError("Empty adapter")
    directory = run / "adapter_gguf"
    started = time.monotonic()
    model.save_pretrained_gguf(str(directory), tokenizer, save_method="lora",
                               quantization_method="q8_0")
    path = gguf_path(run, directory)
    result = dict(path=path, bytes=(run / path).stat().st_size, seconds=time.monotonic()-started)
    print("GGUF adapter", result, flush=True)
    return result


def export(model, tokenizer, run, manifest, merge):
    adapter = export_adapter(model, tokenizer, run)
    outputs = dict(adapter_dir="adapter", adapter_gguf=adapter["path"], merged_gguf=None)
    # Only opt in after confirming direct packed merge support for this exact quant.
    if merge and manifest["training"]["where"] == "local":
        started = time.monotonic()
        staging = run / "merge_pending"
        try:
            model.save_pretrained_gguf(str(staging), tokenizer,
                                       quantization_method=manifest["base_model"]["quant"].lower())
            first = Path(gguf_path(run, staging)).relative_to(staging.name)
            staging.rename(run / "merged_gguf")
            outputs["merged_gguf"] = (Path("merged_gguf") / first).as_posix()
        except Exception as exc:
            (run / "merge_error.txt").write_text(str(exc), encoding="utf-8")
        print("Merge seconds", time.monotonic() - started)
    publish(run, dict(manifest, outputs=outputs))
