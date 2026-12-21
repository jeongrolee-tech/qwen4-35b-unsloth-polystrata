"""Local night supervisor. The lock and the time budget span all stages."""
import argparse
from contextlib import contextmanager
from datetime import datetime
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
import traceback

import psutil
from probe import pressure, sample

LOCK = Path(".locks/gpu.lock")
COUNTS = {"activate_my_card": 3, "eval-00000": 458}
NIGHT_LIMIT_HOURS = 6


def check_deadline(elapsed_s):
    if elapsed_s >= NIGHT_LIMIT_HOURS * 3600:
        raise TimeoutError(f"Night exceeded {NIGHT_LIMIT_HOURS} hours")


def metrics(rows, steps):
    if [r["step"] for r in rows] != list(range(1, steps + 1)):
        raise ValueError(f"Expected {steps} consecutive steps")
    if any(not math.isfinite(r["loss"]) for r in rows):
        raise ValueError("Nonfinite loss")
    times = [r["seconds"] for r in rows[1:]]
    if any(not math.isfinite(t) or t <= 0 for t in times):
        raise ValueError("Invalid step duration")
    return dict(seconds_per_step=statistics.mean(times), first_loss=rows[0]["loss"],
                last_loss=rows[-1]["loss"], steps=steps)


def g1(counts, seconds):
    if counts != COUNTS:
        raise ValueError(f"R16 failed: {counts}")
    if not 0 < seconds <= 180:
        raise ValueError(f"G1 speed failed: {seconds} s/step")
    return max(60, min(300, math.floor(5400 / seconds)))


@contextmanager
def stage(summary, name):
    start = time.monotonic()
    result = summary["stages"][name] = {"ok": False}
    try:
        yield result
        result["ok"] = True
    except BaseException as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
        raise
    finally:
        result["elapsed_s"] = round(time.monotonic() - start, 3)


def stop_tree(proc):
    if proc.poll() is None:
        try:
            subprocess.run(["taskkill.exe", "/PID", str(proc.pid), "/T", "/F"],
                           timeout=10, check=True)
        except (OSError, subprocess.SubprocessError):
            proc.kill()
        proc.wait()


class Night:
    def __init__(self, run, log, dry):
        self.run, self.log, self.dry = run, log, dry
        self.start = time.monotonic()
        self.token = f"codex night {datetime.now().isoformat()} {os.getpid()}"
        ram = psutil.virtual_memory().available >> 20
        self.summary = dict(run_id=run.name, dry_run=dry, ok=False, error=None, stages={},
                            start_ram_mib=ram, min_ram_mib=ram, max_vram_mib=None,
                            seconds_per_step=None, max_steps=None, first_loss=None,
                            last_loss=None, lock_released=None)

    def emit(self, message):
        print(message, file=self.log, flush=True)
        print(message, flush=True)

    def guard(self):
        check_deadline(time.monotonic() - self.start)
        if LOCK.read_text("utf-8") != self.token:
            raise RuntimeError("GPU lock ownership changed")
        if self.dry:
            return
        data = sample(self.run)
        s = self.summary
        s["min_ram_mib"] = min(s["min_ram_mib"], data["ram_free_mib"])
        s["max_vram_mib"] = max(s["max_vram_mib"] or 0, data["gpu_used_mib"])
        data["elapsed_s"] = round(time.monotonic() - self.start, 3)
        with (self.run / "resources.jsonl").open("a", encoding="utf-8") as stream:
            print(json.dumps(data), file=stream)
        if pressure(data):
            raise RuntimeError(f"Resource protection: {data}")
        check_deadline(data["elapsed_s"])

    def child(self, *args):
        self.guard()
        env = dict(os.environ, TRAIN_LOCK_TOKEN=self.token, HF_HUB_OFFLINE="1",
                   HF_HUB_DISABLE_TELEMETRY="1", PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
        if self.dry:
            env["CUDA_VISIBLE_DEVICES"] = ""
        cmd = [sys.executable, "-B", "-u", *map(str, args)]
        print(cmd, file=self.log, flush=True)
        proc = subprocess.Popen(cmd, env=env, stdout=self.log, stderr=subprocess.STDOUT)
        try:
            while proc.poll() is None:
                try:
                    proc.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    self.guard()
            self.guard()
            if proc.returncode:
                raise RuntimeError(f"{args[0]} exited {proc.returncode}, see night.log")
        finally:
            stop_tree(proc)

    def fit(self, out, steps, result):
        out.mkdir(exist_ok=True)
        try:
            self.child("train/night_worker.py", out, steps, "dry" if self.dry else "live")
        finally:
            stats = out / "summary.json"
            if stats.exists():
                data = json.loads(stats.read_text("utf-8"))
                result["tokenizer_counts"] = data.get("tokenizer_counts")
                if data.get("error"):
                    raise RuntimeError(data["error"])
        if self.dry:
            result["tokenizer_counts"] = COUNTS
            rows = [dict(step=i, seconds=90 if i == 1 else 30, loss=1 / i)
                    for i in range(1, steps + 1)]
        else:
            rows = [json.loads(line) for line in
                    (out / "train_log.jsonl").read_text("utf-8").splitlines()]
        if result.get("tokenizer_counts") != COUNTS:
            raise ValueError("R16 missing or failed")
        result.update(metrics(rows, steps))
        self.summary.update({k: result[k] for k in ("first_loss", "last_loss", "seconds_per_step")})

    def execute(self, fail):
        s = self.summary
        with stage(s, "smoke_r16") as smoke:
            self.fit(self.run / "smoke", 5, smoke)
            self.emit("R16 3/458 | smoke 5 finite losses")
        with stage(s, "g1") as gate:
            seconds = gate["seconds_per_step"] = 181 if fail else smoke["seconds_per_step"]
            steps = s["max_steps"] = g1(smoke["tokenizer_counts"], seconds)
            self.emit(f"G1 {seconds:.2f} s/step | max_steps={steps}")
        with stage(s, "full_r16_export") as full:
            self.fit(self.run, steps, full)
            if not self.dry:
                manifest = json.loads((self.run / "manifest.json").read_text("utf-8"))
                outputs = manifest["outputs"]
                if (outputs["merged_gguf"] is not None or not outputs["adapter_gguf"]
                        or manifest["training"]["max_steps"] != steps):
                    raise ValueError("Unexpected night manifest")
            self.emit("Full + q8_0 adapter | merged_gguf=null")
        with stage(s, "verify"):
            if not self.dry:
                self.child("train/train.py", "--verify-run", self.run.name)
            self.emit("--verify-run OK" + (" (simulated)" if self.dry else ""))

    def launch(self, fail):
        s = self.summary
        self.emit(f"{self.run.name} | available RAM={s['start_ram_mib']} MiB")
        with stage(s, "preflight"):
            if self.dry:
                self.emit("DRY RUN | simulated RAM gate=20 GiB, training and verify | no GPU")
            elif s["start_ram_mib"] < 16384:
                raise RuntimeError("Available RAM below 16 GiB")
        with stage(s, "lock"):
            LOCK.parent.mkdir(exist_ok=True)
            try:
                with LOCK.open("x", encoding="utf-8") as stream:
                    stream.write(self.token)
            except FileExistsError:
                raise RuntimeError("GPU lock busy") from None
            s["lock_released"] = False
        try:
            self.execute(fail)
        finally:
            with stage(s, "release"):
                try:
                    if not self.dry:
                        subprocess.run(["nvidia-smi", "--query-compute-apps=pid", "--format=csv"],
                                       stdout=self.log, stderr=subprocess.STDOUT, timeout=10, check=True)
                finally:
                    if LOCK.read_text("utf-8") != self.token:
                        raise RuntimeError("Lock owner changed, not removing")
                    LOCK.unlink()
                    s["lock_released"] = True
                    self.emit("GPU lock released")

    def finish(self, fail):
        s = self.summary
        try:
            self.launch(fail)
            s["ok"] = True
        except (Exception, KeyboardInterrupt) as exc:
            s["error"] = f"{type(exc).__name__}: {exc}"
            traceback.print_exc(file=self.log)
            self.emit("STOP " + s["error"])
        finally:
            manifest = self.run / "manifest.json"
            if not s["ok"] and manifest.exists():
                try:
                    manifest.rename(self.run / "manifest.invalid.json")
                except OSError as exc:
                    s["error"] += f" | Cannot quarantine manifest: {exc}"
                    self.emit(s["error"])
            s["elapsed_s"] = round(time.monotonic() - self.start, 3)
            path = self.run / "night_summary.json"
            path.write_text(json.dumps(s, indent=2, allow_nan=False), "utf-8")
            self.emit(("OK " if s["ok"] else "FAIL ") + path.as_posix())
        return int(not s["ok"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--simulate-failure", action="store_true")
    args = parser.parse_args()
    if args.simulate_failure and not args.dry_run:
        parser.error("--simulate-failure requires --dry-run")
    suffix = "-dry" if args.dry_run else ""
    run = Path("artifacts/runs") / (datetime.now().strftime("%Y%m%d-%H%M-night-%S%f") + suffix)
    run.mkdir(parents=True)
    with (run / "night.log").open("x", encoding="utf-8") as log:
        return Night(run, log, args.dry_run).finish(args.simulate_failure)


if __name__ == "__main__":
    sys.exit(main())
