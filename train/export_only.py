"""Offline Qwen4 packed LoRA recovery. Run python train/export_only.py RUN_ID."""
import argparse
from datetime import datetime
import hashlib
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import sys
import uuid

import gguf
import numpy as np

from export import publish
from train import base_model, dataset, settings, verify_run

SOURCE = Path("third_party/llama.cpp-src")
REVISION = "165d8a2fefaffe02335ca2c98a225c6b1158b04a"
OUTPUT = "adapter_gguf/adapter-q8_0.gguf"


def read(path):
    return json.loads(path.read_text("utf-8"))


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checkout():
    if not (SOURCE / "convert_lora_to_gguf.py").is_file() or not all(
        (SOURCE / d).is_dir() for d in ("src", "ggml", "common")
    ):
        raise FileNotFoundError(f"Need llama.cpp source at {SOURCE} ({REVISION})")
    rev = subprocess.check_output(["git", "-C", SOURCE, "rev-parse", "HEAD"], text=True).strip()
    if rev != REVISION:
        raise ValueError(f"Expected llama.cpp {REVISION}, found {rev}")
    return SOURCE.resolve()


def base_config(reader):
    """Only the text model dimensions required by llama.cpp's LoRA converter."""
    def get(key):
        return reader.fields["qwen4exp." + key].contents()

    mtp = get("nextn_predict_layers")
    layers = get("block_count") - mtp
    heads = get("ssm.time_step_rank")
    return dict(
        model_type="qwen4_exp_text", architectures=["Qwen4ExpForCausalLM"],
        num_hidden_layers=layers, mtp_num_hidden_layers=mtp,
        hidden_size=get("embedding_length"), num_attention_heads=get("attention.head_count"),
        num_key_value_heads=get("attention.head_count_kv"), head_dim=get("attention.key_length"),
        linear_key_head_dim=get("ssm.state_size"), linear_num_key_heads=get("ssm.group_count"),
        linear_num_value_heads=heads, linear_value_head_dim=get("ssm.inner_size") // heads,
        full_attention_interval=get("full_attention_interval"),
        layer_types=["full_attention" if ratio else "linear_attention"
                     for ratio in get("attention.compress_ratios")[:layers]],
        num_experts=get("expert_count"), vocab_size=len(reader.fields["tokenizer.ggml.tokens"].data),
        tie_word_embeddings=False,
    )


def fuse_qkv_gate(qkv, gate):
    """Keep alpha/r * B @ A unchanged when stacking two independent LoRA pairs."""
    pairs = (qkv, gate)
    rank = sum(a.shape[0] for a, _ in pairs)
    a_out = np.concatenate([a for a, _ in pairs])
    b_out = np.zeros((sum(len(b) for _, b in pairs), rank), dtype=a_out.dtype)
    row = col = 0
    for a, b in pairs:
        r = a.shape[0]
        if not r or b.shape[1] != r:
            raise ValueError("LoRA rank mismatch")
        b_out[row:row + len(b), col:col + r] = b * (rank / r)
        row += len(b)
        col += r
    return a_out, b_out


def decode(tensor):
    return gguf.quants.dequantize(tensor.data, tensor.tensor_type).astype(np.float32)


def packed_tensors(reader, shapes):
    """Match Unsloth's packed-base stamping order, including quantization fallbacks."""
    tensors = {t.name: t for t in reader.tensors}
    for name, tensor in tensors.items():
        stem, side = name.rsplit(".", 1)
        if stem in shapes:
            yield name, tensor.data, tensor.tensor_type
            continue
        fused = stem.replace(".attn_qkv.", ".attn_qkv_gate.")
        if ".attn_gate." in stem and stem.replace(".attn_gate.", ".attn_qkv_gate.") in shapes:
            continue
        if fused not in shapes:
            raise ValueError(f"Unknown target {stem}")
        if side == "lora_b":
            continue
        gate = stem.replace(".attn_qkv.", ".attn_gate.")
        pairs = [tuple(decode(tensors[key + suffix]) for suffix in (".lora_a", ".lora_b"))
                 for key in (stem, gate)]
        if pairs[1][1].shape[0] != shapes[stem.replace(".attn_qkv.", ".ssm_out.")][0]:
            raise ValueError(f"Wrong gate dimensions for {stem}")
        for suffix, matrix in zip((".lora_a", ".lora_b"), fuse_qkv_gate(*pairs)):
            kind = tensors[stem + suffix].tensor_type
            yield fused + suffix, gguf.quants.quantize(matrix, kind), kind


def stamp(raw, target, shapes, shard, size):
    source = gguf.GGUFReader(str(raw))
    writer = gguf.GGUFWriter(str(target), arch="qwen4exp")
    for key, field in source.fields.items():
        if key == "general.architecture" or key.startswith(("GGUF.", "general.base_model.", "adapter.unsloth.")):
            continue
        sub = field.types[-1] if len(field.types) > 1 else None
        writer.add_key_value(key, field.contents(), field.types[0], sub_type=sub)
    writer.add_uint32("general.base_model.count", 1)
    writer.add_string("general.base_model.0.name", Path(shard).stem)
    writer.add_string("adapter.unsloth.base_gguf", shard)
    writer.add_uint64("adapter.unsloth.base_gguf.size", size)
    for name, data, kind in packed_tensors(source, shapes):
        writer.add_tensor(name, data, raw_dtype=kind)
    writer.write_header_to_file()
    writer.write_kv_data_to_file()
    writer.write_tensors_to_file()
    writer.close()


def validate(path, shapes, cfg):
    result = gguf.GGUFReader(str(path))
    expected = {"general.architecture": "qwen4exp", "general.type": "adapter",
                "adapter.type": "lora", "adapter.lora.alpha": cfg["lora"]["alpha"]}
    if any(result.fields[k].contents() != value for k, value in expected.items()):
        raise ValueError("Incorrect GGUF adapter metadata")
    tensors = {t.name: t for t in result.tensors}
    stems = {name.rsplit(".", 1)[0] for name in tensors}
    if len(stems) != 100 or len(result.tensors) != 2 * len(stems):
        raise ValueError("Expected 100 Qwen4 attention LoRA pairs")
    for stem in stems:
        x, y = shapes[stem]
        rank = cfg["lora"]["r"] * (2 if ".attn_qkv_gate." in stem else 1)
        for side, shape in (("a", (x, rank)), ("b", (rank, y))):
            tensor = tensors[stem + ".lora_" + side]
            if tuple(tensor.shape) != shape or not np.isfinite(decode(tensor)).all():
                raise ValueError(f"Invalid {tensor.name}")


def make_manifest(run, base, info, cfg, created):
    adapter = read(run / "adapter/adapter_config.json")
    lora = cfg["lora"]
    if (adapter["init_lora_weights"] is not True or adapter["peft_type"] != "LORA"
            or any(adapter.get(k) for k in ("use_rslora", "use_dora", "rank_pattern",
                                            "alpha_pattern", "fan_in_fan_out", "modules_to_save"))
            or (adapter["r"], adapter["lora_alpha"], adapter["lora_dropout"]) !=
               (lora["r"], lora["alpha"], lora["dropout"])):
        raise ValueError("Expected ordinary linear LoRA matching configs/train.yaml")
    stats = read(run / "summary.json")
    rows = [json.loads(line) for line in (run / "train_log.jsonl").read_text("utf-8").splitlines()]
    if (not 60 <= len(rows) <= 300
            or any(r["step"] != i or not math.isfinite(r["loss"]) or not r["seconds"] > 0
                   for i, r in enumerate(rows, 1))
            or not math.isclose(statistics.mean(r["seconds"] for r in rows[1:]), stats["seconds_per_step"])
            or not math.isclose(statistics.mean(r["loss"] for r in rows[-10:]), stats["last_mean"])
            or stats["tokenizer_counts"] != {"activate_my_card": 3, "eval-00000": 458}):
        raise ValueError("Incomplete or inconsistent training logs")
    fields = ("seed", "max_seq_length", "learning_rate", "per_device_batch", "grad_accum")
    return dict(
        schema_version=1, run_id=run.name, created_at=created, base_model=base, dataset=info,
        lora=dict(lora, experts_trained=False),
        training=dict(where="local", max_steps=len(rows), seconds_per_step=stats["seconds_per_step"],
                      wall_seconds=stats["wall_seconds"], **{k: cfg[k] for k in fields}),
        metrics=dict(train_loss_final=rows[-1]["loss"], eval_loss_before=stats["eval_loss_before"],
                     eval_loss_after=stats["eval_loss_after"]),
        outputs=dict(adapter_dir="adapter", adapter_gguf=OUTPUT, merged_gguf=None),
        versions={k: version(k) for k in ("unsloth", "unsloth_zoo", "transformers", "torch", "gguf")})


def recover(run_id):
    if not re.fullmatch(r"[0-9]{8}-[0-9]{4}-[a-z0-9-]+", run_id):
        raise ValueError("Invalid run_id")
    run = Path("artifacts/runs") / run_id
    source = checkout()
    root, base = base_model()
    _, info = dataset()
    cfg = settings()
    manifest = run / "manifest.json"
    existing = read(manifest) if manifest.exists() else None
    if existing is not None:
        verify_run(run_id, base, info)
    created = existing["created_at"] if existing else datetime.now().astimezone().isoformat()
    candidate = make_manifest(run, base, info, cfg, created)
    if existing is not None and existing != candidate:
        raise ValueError("Manifest differs: " + str([k for k in candidate if candidate[k] != existing[k]]))

    shard = base["gguf_shard1"]
    size = sum((root / name).stat().st_size for name in (shard, shard.replace("00001-of-", "00002-of-")))
    reader = gguf.GGUFReader(str(root / shard))
    shapes = {t.name: tuple(t.shape) for t in reader.tensors}
    scratch = run / (".export-" + uuid.uuid4().hex)
    scratch.mkdir()
    try:
        folder = scratch / "base"
        folder.mkdir()
        (folder / "config.json").write_text(json.dumps(base_config(reader)), "utf-8")
        raw, packed = scratch / "split.gguf", scratch / "packed.gguf"
        cmd = [sys.executable, "-B", source / "convert_lora_to_gguf.py", run / "adapter",
               "--base", folder, "--outtype", "q8_0", "--outfile", raw]
        subprocess.run(cmd, check=True, env=dict(os.environ, HF_HUB_OFFLINE="1", CUDA_VISIBLE_DEVICES="-1"))
        stamp(raw, packed, shapes, shard, size)
        validate(packed, shapes, cfg)
        digest = sha(packed)
        print(f"Rebuilt {packed.stat().st_size} bytes, SHA-256 {digest}")
        dest = run / OUTPUT
        if dest.exists():
            if sha(dest) != digest:
                raise ValueError("Existing GGUF differs, leaving it untouched")
        elif existing is not None:
            raise FileNotFoundError(dest)
        else:
            dest.parent.mkdir(exist_ok=True)
            os.link(packed, dest)  # Atomic, never replaces an existing file.
        if existing is None:
            publish(run, candidate)
        else:
            print("GGUF and manifest match, no changes")
        verify_run(run_id, base, info)
    finally:
        shutil.rmtree(scratch)


if __name__ == "__main__":
    os.environ.update(HF_HUB_OFFLINE="1", CUDA_VISIBLE_DEVICES="-1")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run_id")
    recover(parser.parse_args().run_id)
