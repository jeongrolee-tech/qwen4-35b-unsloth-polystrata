# Evaluation & Speed Comparison (COMPARE)

Generated: `2026-12-21T03:05:46+09:00`

## 1. All Evaluation Runs

| eval_id | case | engine | model | n | accuracy | valid_rate | p50 (ms) | p95 (ms) | eval_sha256 |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| `B0-polystrata-base` | B0 | polystrata | `base` | 385 | 71.95% | 98.70% | 1675.1 | 2307.5 | `68aec19c559c` |
| `B0L-llamacpp-base` | B0L | llamacpp | `base` | 385 | 68.83% | 92.47% | 357.9 | 870.2 | `68aec19c559c` |
| `F2L-llamacpp-20261221-0034-night-09842198` | F2L | llamacpp | `20261221-0034-night-09842198` | 385 | 77.66% | 100.00% | 369.1 | 849.1 | `68aec19c559c` |

## 2. Before vs After Comparison (Same Engine & Same `eval_sha256` Only)

| Engine | Pair | Base Acc | FT Acc | Δ Acc | Base Valid | FT Valid | Δ Valid | Base p50/p95 (ms) | FT p50/p95 (ms) | Flips (W→R / R→W / Net) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| llamacpp | `B0L` → `F2L` (`20261221-0034-night-09842198`) | 68.83% | 77.66% | +8.83 pp | 92.47% | 100.00% | +7.53 pp | 357.9 / 870.2 | 369.1 / 849.1 | 41 / 7 / +34 |

> 측정 조건: `B0L`과 `F2L` 모두 2026-12-21 새벽 데스크톱 앱을 닫은 상태(가용 RAM ~19–20.5 GiB)에서 측정했습니다.

> Note: Multiple engines present (llamacpp, polystrata). Per `docs/INTERFACE.md` I6, accuracy deltas are never calculated across different engines.

## 3. PolyStrata Speed & Memory (`speed.json`)

> 측정 조건 (R09): 데스크톱 앱이 열린 상태에서 측정된 **작업 중 측정 (하한)** 수치입니다.

| eval_id | prompt | tokens in | out | TTFT (s) | prefill (tok/s) | decode (tok/s) | cache hit | MTP acc | peak VRAM (GiB) | peak RAM (GiB) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `B0-polystrata-base` | short | 33 | 256 | 0.93 | 36.20 | 37.40 | 82.6% | 78.7% | 7.02 | 28.06 |
| `B0-polystrata-base` | long-2000 | 2959 | 256 | 14.51 | 204.70 | 29.00 | 81.5% | 59.7% | 7.01 | 28.32 |

## 4. Run Metadata

- **`B0-polystrata-base`**: `eval_sha256=68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9`, `server_args='--model <QWEN4_GGUF_DIR>/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf --max-context 8192 --expert-profile third_party/PolyStrata-data/packs/qwen4-qwen4-35b-a3b-ud-q4_k_xl/expert-profile.txt --kv q8_0 --vram-reserve-mib 640 --threads 15 --cold-q2-lut --tail-skip 4 --defer-rank 4'`
- **`B0L-llamacpp-base`**: `eval_sha256=68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9`, `server_args='-m <QWEN4_GGUF_DIR>/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf --host 127.0.0.1 --port 8081 -c 8192 --jinja -fa on --cache-type-k q8_0 --cache-type-v q8_0 --n-cpu-moe 40'`
- **`F2L-llamacpp-20261221-0034-night-09842198`**: `eval_sha256=68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9`, `server_args='-m <QWEN4_GGUF_DIR>/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf --host 127.0.0.1 --port 8081 -c 8192 --jinja -fa on --cache-type-k q8_0 --cache-type-v q8_0 --n-cpu-moe 40 --lora artifacts/runs/20261221-0034-night-09842198/adapter_gguf/adapter-q8_0.gguf'`
