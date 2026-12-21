# Evaluation & Speed Comparison (COMPARE)

Generated: `2026-12-21T10:44:10+09:00`

## 1. All Evaluation Runs

| eval_id | case | engine | model | n | accuracy | valid_rate | p50 (ms) | p95 (ms) | eval_sha256 |
|---|---|---|---|---:|---:|---:|---:|---:|---|
| `B0-polystrata-base` | B0 | polystrata | `base` | 385 | 73.51% | 99.22% | 515.8 | 609.3 | `68aec19c559c` |
| `B0L-llamacpp-base` | B0L | llamacpp | `base` | 385 | 68.83% | 92.47% | 357.9 | 870.2 | `68aec19c559c` |
| `F2L-llamacpp-20261221-0034-night-09842198` | F2L | llamacpp | `20261221-0034-night-09842198` | 385 | 77.66% | 100.00% | 369.1 | 849.1 | `68aec19c559c` |

## 2. Before vs After Comparison (Same Engine & Same `eval_sha256` Only)

| Engine | Pair | Base Acc | FT Acc | Δ Acc | Base Valid | FT Valid | Δ Valid | Base p50/p95 (ms) | FT p50/p95 (ms) | Flips (W→R / R→W / Net) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| llamacpp | `B0L` → `F2L` (`20261221-0034-night-09842198`) | 68.83% | 77.66% | +8.83 pp | 92.47% | 100.00% | +7.53 pp | 357.9 / 870.2 | 369.1 / 849.1 | 41 / 7 / +34 |

> 측정 조건: `B0L`과 `F2L` 모두 2026-12-21 새벽 데스크톱 앱을 닫은 상태(가용 RAM ~19–20.5 GiB)에서 측정했습니다.

> Note: Multiple engines present (llamacpp, polystrata). Per `docs/INTERFACE.md` I6, accuracy deltas are never calculated across different engines.

## 3. PolyStrata Speed & Memory (`speed.json`)

> 측정 조건 (R24): 데스크톱 앱을 닫은 상태(가용 RAM ≥ 19 GiB)에서 측정했습니다.

| eval_id | prompt | tokens in | out | TTFT (s) | prefill (tok/s) | decode (tok/s) | cache hit | MTP acc | peak VRAM (GiB) | peak RAM (GiB) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `B0-polystrata-base` | short | 33 | 256 | 0.29 | 120.30 | 78.20 | 84.2% | 71.6% | 6.84 | 22.34 |
| `B0-polystrata-base` | long-2000 | 2959 | 256 | 11.90 | 250.00 | 78.00 | 81.5% | 78.9% | 7.37 | 23.51 |

## 4. API Speed & 385-Row Latency (`speed_api.json`)

> 측정 조건 (R24): 두 엔진 모두 데스크톱 앱을 닫은 상태(가용 RAM ≥ 19 GiB)에서 동일 API 설정(`max_tokens=128, warmup=1, repeats=2`)으로 측정했습니다. (I6: 엔진이 다른 정확도 차이는 계산하지 않습니다.)

| eval_id | engine | 385-row p50 (ms) | 385-row p95 (ms) | API TTFT p50 (ms) | API TTFT p95 (ms) | API decode mean (tok/s) | API peak VRAM (GiB) |
|---|---|---:|---:|---:|---:|---:|---:|
| `B0-polystrata-base` | polystrata | 515.8 | 609.3 | 113.8 | 541.3 | 80.74 | 7.09 |
| `B0L-llamacpp-base` | llamacpp | 357.9 | 870.2 | 107.7 | 5780.9 | 34.77 | 3.51 |

## 5. Run Metadata

- **`B0-polystrata-base`**: `eval_sha256=68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9`, `server_args='--model <QWEN4_GGUF_DIR>/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf --max-context 8192 --expert-profile third_party/PolyStrata-data/packs/qwen4-qwen4-35b-a3b-ud-q4_k_xl/expert-profile.txt --kv q8_0 --vram-reserve-mib 640 --threads 15 --cold-q2-lut --tail-skip 4 --defer-rank 4'`
- **`B0L-llamacpp-base`**: `eval_sha256=68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9`, `server_args='-m <QWEN4_GGUF_DIR>/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf --host 127.0.0.1 --port 8081 -c 8192 --jinja -fa on --cache-type-k q8_0 --cache-type-v q8_0 --n-cpu-moe 40'`
- **`F2L-llamacpp-20261221-0034-night-09842198`**: `eval_sha256=68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9`, `server_args='-m <QWEN4_GGUF_DIR>/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf --host 127.0.0.1 --port 8081 -c 8192 --jinja -fa on --cache-type-k q8_0 --cache-type-v q8_0 --n-cpu-moe 40 --lora artifacts/runs/20261221-0034-night-09842198/adapter_gguf/adapter-q8_0.gguf'`
