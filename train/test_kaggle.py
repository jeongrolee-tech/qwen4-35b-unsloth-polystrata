"""CPU tests for the Kaggle training path. Run with unittest discover -s train."""
import json
import contextlib
import io
import shutil
import struct
import zipfile
from uuid import uuid4
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import MagicMock, patch

import train


class KaggleTest(unittest.TestCase):
    def test_notebook(self):
        notebook = json.loads(Path("notebooks/kaggle_train.ipynb").read_text("utf-8"))
        code = {cell["id"]: "".join(cell["source"]) for cell in notebook["cells"]
                if cell["cell_type"] == "code"}
        for name, source in code.items():
            compile(source, name, "exec")
        tmp = Path("notebooks") / ("test-" + uuid4().hex)
        tmp.mkdir()
        self.addCleanup(shutil.rmtree, tmp)
        inputs = tmp / "input"
        output = tmp / "working"
        source = inputs / "datasets" / "owner" / "dataset"
        ns = {"output": output, "work": output / "b77"}
        exec(code["inputs"].split('inputs = Path("/kaggle/input")')[0], ns)
        for rel in ns["required"]:
            (source / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(rel, source / rel)
        with contextlib.redirect_stdout(io.StringIO()):
            ns["stage"](inputs, ns["work"])
            (source / "data/processed/eval.jsonl").write_bytes(b"invalid")
            with self.assertRaises(ValueError):
                ns["stage"](inputs, ns["work"])
        for rel in ns["required"]:
            self.assertEqual((ns["work"] / rel).read_bytes(), Path(rel).read_bytes())

        exec(code["smoke"].split("smoke_ok = False")[0], ns)
        exec(code["full"], ns)  # Default must not launch training.
        run = ns["runs"] / "20261220-0101-smoke-r16"
        (run / "adapter").mkdir(parents=True)
        (run / "adapter/adapter_model.safetensors").write_bytes(b"mock")
        (run / "sample.txt").write_text("[LOSS START]test", encoding="utf-8")
        (run / "train_log.jsonl").write_text("".join(
            json.dumps(dict(step=i, loss=1.0, seconds=2)) + "\n" for i in range(1, 6)))
        from export import export_adapter
        model = MagicMock()
        def write_gguf(directory, tokenizer, **kwargs):
            self.assertEqual(kwargs, dict(save_method="lora", quantization_method="q8_0"))
            Path(directory).mkdir()
            (Path(directory) / "test.gguf").write_bytes(struct.pack("<4sIQQ", b"GGUF", 3, 1, 1))
        model.save_pretrained_gguf.side_effect = write_gguf
        adapter = export_adapter(model, None, run)
        self.assertFalse((run / "manifest.json").exists())
        (run / "summary.json").write_text(json.dumps(dict(
            precision="fp16", gpu_peaks_mib=[10, 20], allocated_peaks_mib=[5, 6], adapter_gguf=adapter,
            tokenizer_counts={"activate_my_card": 3, "eval-00000": 458})))
        with contextlib.redirect_stdout(io.StringIO()) as output_text:
            ns["report"](run)
        self.assertIn('"activate_my_card": 3', output_text.getvalue())
        self.assertIn('"eval-00000": 458', output_text.getvalue())
        manifest = dict(run_id=run.name, training=dict(where="kaggle"), outputs=dict(merged_gguf=None),
                        base_model=dict(shard1_size_bytes=ns["expected_size"]),
                        dataset=dict(eval_sha256=ns["expected_sha256"]["eval.jsonl"]))
        (run / "manifest.json").write_text(json.dumps(manifest))
        with zipfile.ZipFile(ns["package"](run)) as archive:
            self.assertEqual({Path(p).parts[1] for p in archive.namelist()},
                             {"adapter", "adapter_gguf", "train_log.jsonl", "summary.json", "manifest.json"})
            self.assertTrue(all(p.startswith(run.name + "/") for p in archive.namelist()))

    def test_tokenizer_mismatch_prevents_training(self):
        for full_steps in (None, 60):
            for label_count, prompt_count in ((5, 458), (3, 619), (5, 619)):
                with self.subTest(steps=full_steps, label=label_count, prompt=prompt_count):
                    self.run_mock(full_steps, label_count, prompt_count)

    def test_t4_training_arguments(self):
        self.run_mock(None, 3, 458)

    def run_mock(self, full_steps, label_count, prompt_count):
        torch = MagicMock()
        torch.cuda.is_bf16_supported.return_value = True
        torch.cuda.device_count.return_value = 2
        loader = MagicMock()
        tokenizer = MagicMock()
        tokenizer.apply_chat_template.return_value = "prompt"
        tokenizer.encode.side_effect = [range(label_count), range(prompt_count)]
        loader.from_pretrained.return_value = MagicMock(), tokenizer
        loader.get_peft_model.return_value.named_parameters.return_value = [
            ("q_proj.lora_A.weight", SimpleNamespace(requires_grad=True))]
        unsloth = SimpleNamespace(FastLanguageModel=loader, is_bfloat16_supported=lambda: False)
        options = MagicMock()
        fake = SimpleNamespace(TrainingArguments=options, TrainerCallback=object,
                               Trainer=MagicMock(side_effect=StopIteration), default_data_collator=None)
        row = json.loads(Path("data/processed/eval.jsonl").read_text("utf-8").splitlines()[0])
        stats = {}
        mismatch = (label_count, prompt_count) != (3, 458)
        with patch.dict(sys.modules, {"unsloth": unsloth, "torch": torch, "transformers": fake}), \
                patch.object(train, "encode", return_value={"input_ids": [1]}):
            with self.assertRaisesRegex(ValueError, "R16 tokenizer mismatch") if mismatch else self.assertRaises(StopIteration):
                train.fit(SimpleNamespace(where="kaggle", full_steps=full_steps, smoke=not full_steps),
                          train.settings(), Path("."), {"gguf_shard1": "test.gguf"},
                          {"train": [row], "eval": [row]}, {}, Path("."), stats, bf16=train.native_bf16())
        tokenizer.apply_chat_template.assert_called_once_with(
            row["messages"], tokenize=False, add_generation_prompt=True, enable_thinking=False)
        self.assertEqual(stats["tokenizer_counts"], {"activate_my_card": label_count, "eval-00000": prompt_count})
        if mismatch:
            loader.get_peft_model.assert_not_called()
            fake.Trainer.assert_not_called()
            return
        options.assert_called_once()
        self.assertIs(options.call_args.kwargs["fp16"], True)
        self.assertIs(options.call_args.kwargs["bf16"], False)
        self.assertEqual(options.call_args.kwargs["max_steps"], 5)
        torch.cuda.is_bf16_supported.assert_not_called()
