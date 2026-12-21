"""Bounded local diagnostics. The parent keeps the GPU lock and samples the worker."""
import ctypes
import json
import shutil
import subprocess
import sys
import time


def sample(root):
    import psutil
    mem = psutil.virtual_memory()
    disk = psutil.disk_io_counters()
    gpu = subprocess.check_output(
        ["nvidia-smi", "-i", "0", "--query-gpu=memory.used,memory.free",
         "--format=csv,noheader,nounits"], timeout=5, text=True)
    used, free = map(int, gpu.strip().split(","))
    data = dict(gpu_used_mib=used, gpu_free_mib=free, ram_free_mib=mem.available >> 20,
                ram_used_mib=(mem.total-mem.available) >> 20, disk_free_mib=shutil.disk_usage(root).free >> 20,
                disk_read_bytes=disk.read_bytes, disk_write_bytes=disk.write_bytes)
    if sys.platform == "win32":
        # PERFORMANCE_INFORMATION on 64-bit Windows: SIZE_T slots after cb + padding.
        perf = (ctypes.c_size_t * 16)()
        if ctypes.sizeof(ctypes.c_size_t) != 8 or not ctypes.windll.psapi.GetPerformanceInfo(
                perf, ctypes.sizeof(perf)):
            raise RuntimeError("Cannot read system commit")
        data["commit_free_mib"] = (perf[2]-perf[1])*perf[10] >> 20
        data["commit_limit_mib"] = perf[2]*perf[10] >> 20
    return data


def pressure(data):
    # Local stop thresholds for this experiment, not Unsloth settings.
    return (data["ram_free_mib"] < 512 or data.get("commit_free_mib", 8192) < 4096
            or data["disk_free_mib"] < 8192)


def supervise(root, run, env):
    run.mkdir(parents=True, exist_ok=False)
    print(run, flush=True)
    start = time.monotonic()
    first = sample(root)
    child = None
    with (run / "resources.jsonl").open("x", encoding="utf-8", newline="\n") as log:
        try:
            while True:
                data = sample(root) if child else first.copy()
                data["elapsed_s"] = round(time.monotonic()-start, 3)
                for key in ("disk_read_bytes", "disk_write_bytes"):
                    data[key] -= first[key]
                print(json.dumps(data), file=log, flush=True)
                if child and child.poll() is not None:
                    return child.returncode
                if pressure(data) or data["elapsed_s"] > 900:
                    raise RuntimeError(f"Stopping probe due to memory, disk or time limit: {data}")
                if child is None:
                    env["TRAIN_PROBE_DIR"] = str(run)
                    child = subprocess.Popen([sys.executable, *sys.argv], env=env)
                try:
                    child.wait(timeout=0.5)
                except subprocess.TimeoutExpired:
                    pass
        finally:
            if child and child.poll() is None:
                child.kill()
                child.wait()


def transfer(root, base, stats):
    """Read two 64 MiB windows in bounded chunks. No tensor decoding or training."""
    import torch
    buf = bytearray(8 << 20)
    host = torch.frombuffer(buf, dtype=torch.uint8)
    stats["cuda_free_before_mib"] = torch.cuda.mem_get_info()[0] >> 20
    if stats["cuda_free_before_mib"] < 1024:
        raise RuntimeError("Insufficient free VRAM for probe")
    device = torch.empty_like(host, device="cuda")
    torch.cuda.synchronize()
    name = base["gguf_shard1"]
    stats["transfers"] = []
    for shard in (name, name.replace("-00001-of-", "-00002-of-")):
        start = time.monotonic()
        with (root / shard).open("rb", buffering=0) as f:
            f.seek(64 << 20)
            for _ in range(8):
                if f.readinto(buf) != len(buf):
                    raise EOFError(shard)
                device.copy_(host)
            torch.cuda.synchronize()
            elapsed = time.monotonic()-start
            if not torch.equal(device.cpu(), host):
                raise RuntimeError("Transfer verification failed")
        stats["transfers"].append(dict(shard=shard, mib=64, seconds=elapsed))
    stats["cuda_free_after_mib"] = torch.cuda.mem_get_info()[0] >> 20
    stats["peak_allocated_mib"] = torch.cuda.max_memory_allocated() / 2**20
