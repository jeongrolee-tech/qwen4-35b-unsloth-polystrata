import json
from pathlib import Path
import shutil
import struct
import sys
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from uuid import uuid4

sys.path.insert(0, str(Path("train").resolve()))
from inputs import base_model, dataset, encode
from prepare_data import LABELS, build, record, save
from train import fit, settings, verify_run, probe_data
from probe import pressure
from export import publish, export
import jsonschema

EXAMPLES = Path("contracts/examples")
HEADER = struct.pack("<4sIQQ", b"GGUF", 3, 1, 1)


class Tokenizer:
    eos_token_id = ord("!")

    def apply_chat_template(self, messages, *, tokenize, add_generation_prompt, enable_thinking):
        if tokenize or enable_thinking:
            raise AssertionError()
        prefix = "prompt<think></think>"
        return prefix if add_generation_prompt else prefix + messages[-1]["content"] + "!\n"

    def encode(self, text, *, add_special_tokens):
        return list(map(ord, text))


class Pipeline(unittest.TestCase):
    def setUp(self):
        self.tmp = Path("artifacts/runs") / ("test-" + uuid4().hex)
        self.tmp.mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.tmp)
        self.manifest = json.loads((EXAMPLES / "run_manifest.example.json").read_text("utf-8"))

    def test_examples(self):
        labels = json.loads((EXAMPLES / "labels.sample.json").read_text("utf-8"))
        for split in ("train", "eval"):
            lines = (EXAMPLES / f"{split}.sample.jsonl").read_text("utf-8").splitlines()
            for i, line in enumerate(lines):
                row = json.loads(line)
                self.assertEqual(row, record(split, i, row["messages"][1]["content"], row["label"], labels))
            row = json.loads(Path(f"train/{split}.sample.jsonl").read_text("utf-8"))
            self.assertEqual(row, record(split, 0, row["messages"][1]["content"], row["label"]))

    def test_mock_smoke(self):
        model = MagicMock()
        model.named_parameters.return_value = [("q_proj.lora_A.weight", SimpleNamespace(requires_grad=True))]
        loader = MagicMock()
        tokenizer = Tokenizer()
        tokenizer.save_pretrained = MagicMock()
        loader.from_pretrained.return_value = model, tokenizer
        loader.get_peft_model.return_value = model
        torch = MagicMock()
        torch.cuda.max_memory_allocated.return_value = 2**20
        class FakeTrainer:
            def __init__(self, **kwargs):
                self.callback = kwargs["callbacks"][0]
                self.steps = kwargs["args"].max_steps

            def train(self):
                for i in range(self.steps):
                    state = SimpleNamespace(global_step=i+1)
                    self.callback.on_step_begin(None, state, None)
                    self.callback.on_step_end(None, state, None)
                    self.callback.on_log(None, state, None, {"loss": 1.0})
        fake = SimpleNamespace(Trainer=FakeTrainer, TrainerCallback=object,
                               TrainingArguments=SimpleNamespace, default_data_collator=None)
        splits = {s: [record(s, 0, "Text", LABELS[0])] for s in ("train", "eval")}
        stats = {}
        with patch.dict(sys.modules, {"torch": torch, "transformers": fake,
                                      "unsloth": SimpleNamespace(FastLanguageModel=loader)}):
            fit(SimpleNamespace(full_steps=None), settings(), self.tmp, self.manifest["base_model"],
                splits, {}, self.tmp, stats)
        kwargs = loader.from_pretrained.call_args.kwargs
        self.assertTrue(kwargs["local_files_only"] and kwargs["gguf_packed"])
        self.assertEqual(kwargs["offload_layers"], "auto")
        self.assertEqual(len((self.tmp / "train_log.jsonl").read_text().splitlines()), 5)
        model.save_pretrained.assert_called_once()
        tokenizer.save_pretrained.assert_called_once()
        self.assertFalse((self.tmp / "manifest.json").exists())
        one = self.tmp / "one"
        one.mkdir()
        stats = {}
        with patch.dict(sys.modules, {"torch": torch, "transformers": fake,
                                      "unsloth": SimpleNamespace(FastLanguageModel=loader)}):
            fit(SimpleNamespace(full_steps=None, one_step=True), settings(True), self.tmp,
                self.manifest["base_model"], probe_data(), {}, one, stats)
        self.assertEqual(len((one / "train_log.jsonl").read_text().splitlines()), 1)
        self.assertGreaterEqual(stats["seconds_per_step"], 0)
        self.assertEqual(loader.from_pretrained.call_args.kwargs["max_seq_length"], 512)
        self.assertEqual(loader.get_peft_model.call_args.kwargs["r"], 4)
        self.assertEqual(settings()["lora"]["r"], 16)

    def test_pressure(self):
        data = dict(ram_free_mib=2000, commit_free_mib=32000, disk_free_mib=100000)
        self.assertFalse(pressure(data))
        for key in data:
            self.assertTrue(pressure({**data, key: 300}))

    def test_repeat_and_contract(self):
        rows = [(f"Input {i}", label) for i in range(20) for label in LABELS]
        first = build(rows, rows)
        self.assertEqual(first, build(rows, rows))
        save(first, self.tmp)
        save(first, self.tmp)
        splits, info = dataset(self.tmp)
        self.assertEqual((info["train_rows"], info["eval_rows"]), (1200, 385))
        for split, records in splits.items():
            self.assertEqual(len({r["id"] for r in records}), len(records))
            for row in records:
                self.assertIn(row["label"], LABELS)
                self.assertEqual(row["messages"][0], splits["train"][0]["messages"][0])
                if split == "train":
                    self.assertEqual(row["messages"][2], {"role": "assistant", "content": row["label"]})
                else:
                    self.assertEqual([m["role"] for m in row["messages"]], ["system", "user"])
        with self.assertRaises(FileExistsError):
            save({"eval.jsonl": b"changed"}, self.tmp)

    def test_mask(self):
        row = record("eval", 0, "Test", LABELS[0])
        encoded = encode(Tokenizer(), row, 1024, self.tmp / "sample.txt")
        self.assertEqual(encoded["labels"], [-100]*len("prompt<think></think>") + list(map(ord, LABELS[0]+"!")))
        with self.assertRaises(ValueError):
            encode(Tokenizer(), row, 5)
        class Wrong(Tokenizer):
            def apply_chat_template(self, messages, **kwargs):
                return "wrong" if kwargs["add_generation_prompt"] else super().apply_chat_template(messages, **kwargs)
        with self.assertRaises(ValueError):
            encode(Wrong(), row, 1024)

    def test_shards_and_settings(self):
        self.assertEqual(settings()["lora"]["r"], 16)
        env = self.tmp / "env"
        env.write_text(Path("configs/local.env.example").read_text("utf-8").replace(
            "QWEN4_GGUF_DIR=", f"QWEN4_GGUF_DIR={self.tmp.as_posix()}"), encoding="utf-8")
        name = self.manifest["base_model"]["gguf_shard1"]
        (self.tmp / name).write_bytes(HEADER)
        with self.assertRaises(FileNotFoundError):
            base_model(env)
        second = self.tmp / name.replace("00001", "00002")
        second.write_bytes(b"X"*24)
        with self.assertRaises(ValueError):
            base_model(env)
        second.write_bytes(HEADER)
        self.assertEqual(base_model(env)[1]["shard1_size_bytes"], len(HEADER))

    def test_manifest(self):
        with self.assertRaises(jsonschema.ValidationError):
            publish(self.tmp, {})
        self.assertFalse((self.tmp / "manifest.json").exists())
        publish(self.tmp, self.manifest)
        self.assertFalse((self.tmp / "manifest.json.tmp").exists())
        with self.assertRaises(FileExistsError):
            publish(self.tmp, self.manifest)

    def test_reject_mismatched_run(self):
        with self.assertRaises(ValueError):
            verify_run("../other", {}, {})
        with patch("train.Path", wraps=Path) as paths:
            run = self.tmp / self.manifest["run_id"]
            run.mkdir()
            paths.side_effect = lambda path: self.tmp if path == "artifacts/runs" else Path(path)
            publish(run, self.manifest)
            with self.assertRaisesRegex(ValueError, "mismatch"):
                verify_run(run.name, self.manifest["base_model"], {})

    def test_adapter_only(self):
        class FakeModel:
            def save_pretrained_gguf(self, path, tokenizer, **kwargs):
                if kwargs != dict(save_method="lora", quantization_method="q8_0"):
                    raise AssertionError()
                Path(path).mkdir()
                (Path(path)/"adapter.gguf").write_bytes(HEADER)
        (self.tmp / "adapter").mkdir()
        (self.tmp / "adapter/adapter_model.safetensors").write_bytes(b"test")
        self.manifest["training"]["where"] = "kaggle"
        export(FakeModel(), None, self.tmp, self.manifest, False)
        out = json.loads((self.tmp/"manifest.json").read_text())["outputs"]
        self.assertIsNone(out["merged_gguf"])
        self.assertEqual(out["adapter_gguf"], "adapter_gguf/adapter.gguf")
