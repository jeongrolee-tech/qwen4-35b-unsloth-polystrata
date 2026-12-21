"""Run from the project root. Default mode only validates local files."""
import argparse
from datetime import datetime
from importlib.metadata import version
import json
import math
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import threading
import time

os.environ["HF_HUB_OFFLINE"] = "1"
os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
from inputs import base_model, dataset, encode, generation_prompt
from prepare_data import LABELS, record


def verify_run(run_id, base, info):
    import jsonschema
    if not re.fullmatch(r"[0-9]{8}-[0-9]{4}-[a-z0-9-]+", run_id):
        raise ValueError("Invalid run_id")
    run = (Path("artifacts/runs") / run_id).resolve(strict=True)
    manifest = json.loads((run / "manifest.json").read_text("utf-8"))
    schema = json.loads(Path("contracts/run_manifest.schema.json").read_text("utf-8"))
    jsonschema.validate(manifest, schema, format_checker=jsonschema.FormatChecker())
    if (manifest["run_id"] != run_id or manifest["base_model"] != base
            or manifest["dataset"] != info):
        raise ValueError("Run, model or dataset mismatch")
    for name, relative in manifest["outputs"].items():
        if relative is None:
            continue
        path = run / relative
        if name == "adapter_dir":
            path /= "adapter_model.safetensors"
        if not path.resolve().is_relative_to(run) or not path.is_file() or not path.stat().st_size:
            raise ValueError(f"Invalid output: {name}")
    print("Verified", run_id)


def settings(one_step=False):
    import yaml
    cfg = yaml.safe_load(Path("configs/train.yaml").read_text("utf-8"))
    lora = cfg["lora"]
    if (cfg["per_device_batch"] != 1 or cfg["seed"] != 3407
            or not 0 < cfg["max_seq_length"] <= 1024 or cfg["grad_accum"] < 1
            or cfg["learning_rate"] <= 0 or lora["r"] < 1 or lora["alpha"] < 1
            or not 0 <= lora["dropout"] < 1
            or set(lora["target_modules"]) != {
                "q_proj", "k_proj", "v_proj", "o_proj", "in_proj_qkv", "in_proj_z", "out_proj"}):
        raise ValueError("Invalid training config")
    if one_step:
        cfg.update(max_seq_length=512, grad_accum=1, warmup_steps=0)
        lora.update(r=4, alpha=4, target_modules=["q_proj", "k_proj", "v_proj", "o_proj"])
    return cfg


def probe_data():
    row = json.loads(Path("train/train.sample.jsonl").read_text("utf-8"))
    if row != record("train", 0, row["messages"][1]["content"], row["label"]):
        raise ValueError("Invalid probe sample")
    # Diagnostic only: the 77-label prompt exceeds 512 tokens. Keep the answer intact.
    short = record("train", 0, row["messages"][1]["content"], row["label"], LABELS[:60])
    return {"train": [short], "eval": [short]}


def monitor(stop, peaks):
    import psutil
    while not stop.is_set():
        mem = psutil.virtual_memory()
        peaks["system_ram_mib"] = max(peaks["system_ram_mib"], (mem.total - mem.available) // 2**20)
        readings = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            text=True, timeout=10)
        used = list(map(int, readings.split()))
        previous = peaks.setdefault("gpu_peaks_mib", [0] * len(used))
        peaks["gpu_peaks_mib"] = [max(a, b) for a, b in zip(previous, used, strict=True)]
        peaks["gpu_mib"] = max(peaks["gpu_peaks_mib"])
        stop.wait(1)


def native_bf16():
    # Torch may include software emulation on Turing.
    from unsloth import is_bfloat16_supported
    return is_bfloat16_supported()


def check_tokenizer(tokenizer, row, stats):
    if row["id"] != "eval-00000":
        raise ValueError("R16 requires eval-00000 as the first evaluation row")
    label_count = len(tokenizer.encode("activate_my_card", add_special_tokens=False))
    _, prompt_ids = generation_prompt(tokenizer, row)
    counts = {"activate_my_card": label_count, "eval-00000": len(prompt_ids)}
    stats["tokenizer_counts"] = counts
    print("R16 tokenizer counts", counts, flush=True)
    if label_count != 3 or len(prompt_ids) != 458:
        raise ValueError(f"R16 tokenizer mismatch: {counts}. Expected activate_my_card=3, "
                         "eval-00000=458. Check the Unsloth qwen4 pre-tokenizer override.")


def fit(args, cfg, root, base, splits, info, run, stats, *, bf16=False):
    from unsloth import FastLanguageModel
    import torch
    from transformers import Trainer, TrainerCallback, TrainingArguments, default_data_collator
    from export import export, export_adapter

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA required")
    stats["precision"] = "bf16" if bf16 else "fp16"
    devices = range(torch.cuda.device_count())
    if getattr(args, "where", None) == "kaggle" and (len(devices) != 2 or bf16):
        raise RuntimeError("Expected two Kaggle T4 GPUs with native FP16 training")
    for device in devices:
        torch.cuda.reset_peak_memory_stats(device)
    length = cfg["max_seq_length"]
    lora = cfg["lora"]
    start = time.monotonic()
    model, tokenizer = FastLanguageModel.from_pretrained(
        model_name=str(root), gguf_file=base["gguf_shard1"], gguf_packed=True,
        offload_layers="auto", max_seq_length=length, local_files_only=True)
    stats["load_seconds"] = time.monotonic() - start
    if not hasattr(tokenizer, "encode") and hasattr(tokenizer, "tokenizer"):
        tokenizer = tokenizer.tokenizer
    if getattr(args, "smoke", False) or args.full_steps:
        check_tokenizer(tokenizer, splits["eval"][0], stats)
    model = FastLanguageModel.get_peft_model(
        model, r=lora["r"], lora_alpha=lora["alpha"], lora_dropout=lora["dropout"],
        target_modules=lora["target_modules"], bias="none",
        use_gradient_checkpointing="unsloth", random_state=cfg["seed"])
    trained = [name for name, p in model.named_parameters() if p.requires_grad]
    if not trained or any("lora_" not in name or any(
            part in name.lower() for part in ("expert", "router", "engram", "visual", "vision"))
            for name in trained):
        raise ValueError("Unexpected trainable parameters")
    model.config.use_cache = False
    evaluation = [encode(tokenizer, row, length, run / "sample.txt" if i == 0 else None)
                  for i, row in enumerate(splits["eval"][:100])]
    training = [encode(tokenizer, row, length) for row in splits["train"]]
    losses, times = [], []

    class Log(TrainerCallback):
        def on_step_begin(self, args, state, control, **kwargs):
            for device in devices:
                torch.cuda.synchronize(device)
            self.start = time.monotonic()

        def on_step_end(self, args, state, control, **kwargs):
            for device in devices:
                torch.cuda.synchronize(device)
            times.append(time.monotonic() - self.start)

        def on_log(self, args, state, control, logs=None, **kwargs):
            if "loss" not in logs:
                return
            loss = float(logs["loss"])
            if not math.isfinite(loss):
                raise ValueError(f"Nonfinite loss at step {state.global_step}")
            losses.append(loss)
            entry = dict(step=state.global_step, loss=loss, seconds=times[-1])
            with (run / "train_log.jsonl").open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(entry) + "\n")

    steps = 1 if getattr(args, "one_step", False) else args.full_steps or 5
    stats["train_tokens_first_row"] = len(training[0]["input_ids"])
    options = TrainingArguments(
        output_dir=str(run), per_device_train_batch_size=cfg["per_device_batch"],
        per_device_eval_batch_size=1, gradient_accumulation_steps=cfg["grad_accum"],
        learning_rate=cfg["learning_rate"], warmup_steps=cfg["warmup_steps"],
        weight_decay=cfg["weight_decay"], optim=cfg["optim"], seed=cfg["seed"],
        max_steps=steps, bf16=bf16, fp16=not bf16, prediction_loss_only=True,
        logging_steps=1, logging_nan_inf_filter=False, save_strategy="no",
        report_to="none", remove_unused_columns=False, dataloader_pin_memory=False)
    trainer = Trainer(model=model, args=options, train_dataset=training, eval_dataset=evaluation,
                      data_collator=default_data_collator, callbacks=[Log()])
    before = trainer.evaluate()["eval_loss"] if args.full_steps else None
    start = time.monotonic()
    trainer.train()
    wall = time.monotonic() - start
    if len(losses) != steps or len(times) != steps:
        raise RuntimeError("Incomplete step logs")
    stats.update(seconds_per_step=statistics.mean(times[1:] or times), wall_seconds=wall,
                 peak_allocated_mib=torch.cuda.max_memory_allocated() / 2**20,
                 allocated_peaks_mib=[torch.cuda.max_memory_allocated(i) / 2**20 for i in devices],
                 first_mean=statistics.mean(losses[:10]), last_mean=statistics.mean(losses[-10:]))
    model.save_pretrained(str(run / "adapter"), safe_serialization=True)
    tokenizer.save_pretrained(str(run / "adapter"))
    if not args.full_steps:
        if getattr(args, "smoke", False) and args.where == "kaggle":
            stats["adapter_gguf"] = export_adapter(model, tokenizer, run)
        return
    after = trainer.evaluate()["eval_loss"]
    if not all(map(math.isfinite, [before, after])):
        raise ValueError("Nonfinite eval loss")
    stats.update(eval_loss_before=before, eval_loss_after=after)
    fields = ("seed", "max_seq_length", "learning_rate", "per_device_batch", "grad_accum")
    manifest = dict(
        schema_version=1, run_id=run.name, created_at=datetime.now().astimezone().isoformat(),
        base_model=base, dataset=info, lora=dict(lora, experts_trained=False),
        training=dict(where=args.where, max_steps=steps, seconds_per_step=stats["seconds_per_step"],
                      wall_seconds=wall, **{k: cfg[k] for k in fields}),
        metrics=dict(train_loss_final=losses[-1], eval_loss_before=before, eval_loss_after=after),
        versions={k: version(k) for k in ("unsloth", "unsloth_zoo", "transformers", "torch", "gguf")})
    export(model, tokenizer, run, manifest, args.direct_merge)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--smoke", action="store_true", help="Five steps only")
    mode.add_argument("--one-step", action="store_true", help="One local r4 step on train.sample.jsonl")
    mode.add_argument("--io-probe", action="store_true", help="Bounded shard to CUDA copy only")
    mode.add_argument("--verify-run", metavar="RUN_ID")
    mode.add_argument("--full-steps", type=int, help="Only after G1 approval, 60-300")
    parser.add_argument("--where", choices=["local", "kaggle", "colab"], default="local")
    parser.add_argument("--direct-merge", action="store_true", help="Requires verified same-quant direct merge")
    args = parser.parse_args()
    probe = args.one_step or args.io_probe
    if probe and args.where != "local":
        parser.error("Diagnostics are local only")
    if args.full_steps is not None and not 60 <= args.full_steps <= 300:
        parser.error("Expected 60-300 steps")
    if args.direct_merge and (not args.full_steps or args.where != "local"):
        parser.error("Merge is local full-run only")
    try:
        root, base = base_model()
        splits, info = (probe_data(), {}) if probe else dataset()
    except (OSError, KeyError, ValueError) as exc:
        parser.error(f"Local input check failed: {exc}")
    if args.verify_run:
        return verify_run(args.verify_run, base, info)
    cfg = settings(args.one_step)
    if not (probe or args.smoke or args.full_steps):
        print(base, info, cfg)
        return
    lock = Path(".locks/gpu.lock")
    if "TRAIN_LOCK_TOKEN" not in os.environ:
        lock.parent.mkdir(exist_ok=True)
        token = f"codex {'X3' if args.full_steps else 'X2'} {datetime.now().isoformat()} {os.getpid()}"
        with lock.open("x", encoding="utf-8") as f:
            f.write(token)
        try:
            env = dict(os.environ, TRAIN_LOCK_TOKEN=token)
            if probe:
                from probe import supervise
                tag = "io" if args.io_probe else "one-r4"
                run = Path("artifacts/runs") / (datetime.now().strftime("%Y%m%d-%H%M-%S-") + tag)
                sys.exit(supervise(root, run, env))
            result = subprocess.run([sys.executable, *sys.argv], env=env)
            sys.exit(result.returncode)
        finally:
            try:
                subprocess.run(["nvidia-smi", "--query-compute-apps=pid", "--format=csv"], timeout=10)
            finally:
                if lock.read_text("utf-8") == token:
                    lock.unlink()
    if (not os.environ["TRAIN_LOCK_TOKEN"].startswith("codex ")
            or lock.read_text("utf-8") != os.environ["TRAIN_LOCK_TOKEN"]):
        raise RuntimeError("GPU lock mismatch")
    if probe:
        from probe import transfer
        run = Path(os.environ["TRAIN_PROBE_DIR"])
        stats = {"mode": "io" if args.io_probe else "one-step"}
        try:
            if args.io_probe:
                transfer(root, base, stats)
            else:
                stats["config"] = cfg
                stats["diagnostic_label_count"] = 60
                stats["max_steps"] = 1
                fit(args, cfg, root, base, splits, info, run, stats, bf16=native_bf16())
        except Exception as exc:
            stats["error"] = str(exc)
            raise
        finally:
            print(stats)
            (run / "summary.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")
        return
    if args.where != "local":
        os.environ["UNSLOTH_FP16_INIT_SCALE"] = "8192"
    tag = "smoke" if args.smoke else "b77"
    run = Path("artifacts/runs") / (datetime.now().strftime("%Y%m%d-%H%M-") + f"{tag}-r{cfg['lora']['r']}")
    run.mkdir(parents=True, exist_ok=False)
    print(run, flush=True)
    stats = dict(system_ram_mib=0, gpu_mib=0,
                 versions={k: version(k) for k in ("unsloth", "unsloth_zoo", "transformers", "torch", "gguf")})
    stop = threading.Event()
    watcher = threading.Thread(target=monitor, args=(stop, stats), daemon=True)
    watcher.start()
    try:
        fit(args, cfg, root, base, splits, info, run, stats, bf16=native_bf16())
    finally:
        stop.set()
        watcher.join()
        print(stats)
        (run / "summary.json").write_text(json.dumps(stats, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
