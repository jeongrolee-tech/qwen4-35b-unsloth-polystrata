import json
from collections import Counter
from pathlib import Path
import re
import struct

from prepare_data import DATA, LABELS, digest, record


def base_model(env=Path("configs/local.env")):
    config = {}
    for line in env.read_text("utf-8-sig").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        key, value = line.split("=", 1)
        config[key.strip()] = value.strip().strip('"')
    folder = config["QWEN4_GGUF_DIR"]
    name = config["QWEN4_GGUF_SHARD1"]
    quant = config["QWEN4_QUANT"]
    if not folder or not re.fullmatch(r"[A-Za-z0-9_-]+", quant):
        raise ValueError("Missing directory or invalid quant")
    if name != f"Qwen4-35B-A3B-{quant}-00001-of-00002.gguf":
        raise ValueError("Wrong shard or quant")
    root = Path(folder).resolve(strict=True)
    for shard in (name, name.replace("-00001-of-", "-00002-of-")):
        with (root / shard).open("rb") as f:
            magic, version, tensors, metadata = struct.unpack("<4sIQQ", f.read(24))
            if magic != b"GGUF" or version != 3 or not tensors or not metadata:
                raise ValueError(f"Invalid GGUF header: {shard}")
    return root, dict(repo="unsloth/Qwen4-35B-A3B-GGUF", quant=quant,
                      gguf_shard1=name, shard1_size_bytes=(root / name).stat().st_size)


def dataset(directory=DATA):
    raw = (directory / "labels.json").read_bytes()
    if json.loads(raw.decode()) != LABELS or b"\r" in raw:
        raise ValueError("Unexpected ClassLabel order or encoding")
    info = dict(name="PolyAI/banking77", labels_sha256=digest(raw))
    splits = {}
    for split, size in (("train", 1200), ("eval", 385)):
        raw = (directory / f"{split}.jsonl").read_bytes()
        rows = [json.loads(line) for line in raw.decode().split("\n") if line]
        if len(rows) != size or b"\r" in raw or b"\n\n" in raw:
            raise ValueError(f"Invalid {split} file")
        for i, row in enumerate(rows):
            if row != record(split, i, row["messages"][1]["content"], row["label"]):
                raise ValueError(f"Invalid {split} row {i}")
        if split == "eval" and Counter(x["label"] for x in rows) != dict.fromkeys(LABELS, 5):
            raise ValueError("Unbalanced eval")
        info[split + "_sha256"] = digest(raw)
        info[split + "_rows"] = size
        splits[split] = rows
    return splits, info


def generation_prompt(tokenizer, row):
    prompt = tokenizer.apply_chat_template(row["messages"][:2], tokenize=False, add_generation_prompt=True,
                                            enable_thinking=False)
    return prompt, tokenizer.encode(prompt, add_special_tokens=False)


def encode(tokenizer, row, limit, sample=None):
    messages = row["messages"][:2]
    label = row["label"]
    prompt, prefix = generation_prompt(tokenizer, row)
    full = tokenizer.apply_chat_template(messages + [{"role": "assistant", "content": label}],
                                         tokenize=False, add_generation_prompt=False,
                                         enable_thinking=False)
    if not full.startswith(prompt + label):
        raise ValueError(f"Generation prefix mismatch: {row['id']}")
    ids = tokenizer.encode(full, add_special_tokens=False)
    n = len(prefix)
    if ids[:n] != prefix or len(ids) > limit:
        raise ValueError(f"Token boundary or length failure: {row['id']} ({len(ids)})")
    target = tokenizer.encode(label, add_special_tokens=False)
    end = n + len(target)
    if ids[n:end] != target or ids[end:end+1] != [tokenizer.eos_token_id]:
        raise ValueError(f"Expected label followed by EOS: {row['id']}")
    if sample:
        sample.write_text(prompt + "[LOSS START]" + full[len(prompt):], encoding="utf-8", newline="\n")
    ids = ids[:end+1]
    return dict(input_ids=ids, attention_mask=[1]*len(ids), labels=[-100]*n + ids[n:])
