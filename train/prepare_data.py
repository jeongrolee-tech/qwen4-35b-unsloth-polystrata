"""PolyAI/banking77 (CC BY 4.0), ClassLabel order and CSV SHA256 from
https://huggingface.co/datasets/PolyAI/banking77/raw/main/dataset_infos.json
"""
import argparse
import csv
import hashlib
import io
import json
from pathlib import Path
import random
from urllib.request import urlopen

DATA = Path("data/processed")
LABELS = json.loads(Path(__file__).with_name("labels.json").read_text("utf-8"))
CHECKSUMS = {
    "train": "b06e26ac675513959a63135f11b94ea7786ed02da65db93a5650d8838cbc664b",
    "test": "d12d6e3bc4c3103966ae786dc435913c0c563dfa328f5a3646d0e62cfeeb474d",
}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def source(split, csv_dir):
    if csv_dir:
        raw = (csv_dir / f"{split}.csv").read_bytes()
    else:
        url = "https://raw.githubusercontent.com/PolyAI-LDN/task-specific-datasets/master/banking_data/"
        with urlopen(url + split + ".csv", timeout=30) as response:
            raw = response.read()
    if digest(raw) != CHECKSUMS[split]:
        raise ValueError(f"Unexpected banking77 {split} checksum")
    reader = csv.reader(io.StringIO(raw.decode("utf-8")), skipinitialspace=True)
    next(reader)
    return list(reader)


def record(split, index, text, label, labels=LABELS):
    if label not in labels or not isinstance(text, str) or not text.strip():
        raise ValueError("Invalid text or label")
    system = ("You are a banking support router. Classify the customer message into exactly one "
              "intent label from the list below. Reply with the label only.\n\nLabels:\n"
              + "\n".join(labels))
    messages = [{"role": "system", "content": system}, {"role": "user", "content": text}]
    if split == "train":
        messages.append({"role": "assistant", "content": label})
    return {"id": f"{split}-{index:05d}", "label": label, "messages": messages}


def build(train, test):
    rng = random.Random(3407)
    samples = rng.sample(train, 1200)
    evaluation = []
    for label in LABELS:
        evaluation.extend(rng.sample([x for x in test if x[1] == label], 5))
    rng.shuffle(evaluation)
    files = {"labels.json": (json.dumps(LABELS) + "\n").encode()}
    for split, rows in (("train", samples), ("eval", evaluation)):
        files[split + ".jsonl"] = "".join(
            json.dumps(record(split, i, *row), ensure_ascii=False) + "\n"
            for i, row in enumerate(rows)
        ).encode()
    return files


def save(files, directory=DATA):
    directory.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        path = directory / name
        if path.exists() and path.read_bytes() != data:
            raise FileExistsError(f"Different data already exists: {path}")
    for name, data in files.items():
        path = directory / name
        if not path.exists():
            with path.open("xb") as stream:
                stream.write(data)
        print(name, digest(path.read_bytes()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv-dir", type=Path, help="Existing original train.csv and test.csv")
    args = parser.parse_args()
    save(build(source("train", args.csv_dir), source("test", args.csv_dir)))
