# TASKS

각 작업은 체크박스를 위에서부터 채운다. 검증 칸은 실제 산출물로 확인한 뒤에만 체크한다. 결과 수치는 자기 `docs/status/<agent>.md`에 적는다.
GPU 표시가 있는 작업은 AGENTS.md의 GPU 락을 잡고 시작한다.

## 파일 소유권

| 에이전트 | 쓰는 경로 | 생성하는 산출물 |
|---|---|---|
| Claude | `README.md`, `AGENTS.md`, `CLAUDE.md`, `.gitignore`, `docs/PLAN.md`, `docs/TASKS.md`, `docs/INTERFACE.md`, `docs/handoff/**`, `docs/status/claude-code.md`, `contracts/**`, `configs/local.env.example` | 리뷰 의견 |
| Codex | `train/**`, `configs/train.yaml`, `notebooks/**`, `tests/train/**`, `docs/status/codex.md` | `data/processed/**`, `artifacts/runs/**` |
| Antigravity | `serve/**`, `bench/**`, `configs/serve.*`, `tests/bench/**`, `docs/status/antigravity.md` | `results/**`, `third_party/**` (설치) |
| 사용자 | `configs/local.env` | 모델 다운로드 |

## 의존 관계

```
사용자: 다운로드 완료 + local.env ──┬──────────────┐
                                    ▼              ▼
X0 ─► X1 ─► X2(GPU) ─► [G1] ─► X3(GPU) ─► X4(GPU) ─► [G3] ─► A4(GPU) ─► A6 ─► [G4]
       │                 └─(로컬 불가)─► X2K (Kaggle) ─┘         │
       ▼                                                         └─(F1 불가)─► A5(GPU) ─┘
A0 ─► A2 ─► A1(GPU) ─► A3(GPU) ─► [G2]
```

X1은 A3보다 먼저 끝나야 한다 (실제 eval.jsonl). A0, A2, X0, X1은 GPU 없이 동시에 진행한다.

---

## Codex: Unsloth 학습 파이프라인

### X0. 학습 환경
- [ ] 의존: 없음
- [ ] 파일: `train/requirements.txt` (필요하면 `train/setup_env.ps1`)
- [ ] 변경: `py -3.12 -m venv .venv-train`. `unsloth`, `unsloth_zoo`, `transformers>=5.18`, `gguf>=0.17.0`, `tiktoken`, `pyyaml`, `jsonschema` 설치. Windows 추가 의존성은 [Unsloth Windows 설치 문서](https://unsloth.ai/docs/get-started/install/windows-installation)를 따른다.
- [ ] 결과: `python -c "import unsloth, torch; print(torch.cuda.get_device_name(0), torch.cuda.is_bf16_supported())"`가 `RTX 5060 ... True`를 출력.
- [ ] 검증: 위 출력과 `pip freeze`의 핵심 버전 5개 (unsloth, unsloth_zoo, transformers, torch, gguf)를 status에 기록.

### X1. 데이터 준비 (CPU)
- [ ] 의존: X0
- [ ] 파일: `train/prepare_data.py`, `tests/train/test_prepare_data.py`
- [ ] 변경: `PolyAI/banking77` → `data/processed/labels.json`, `train.jsonl` (1,200행), `eval.jsonl` (라벨당 5개, 385행). 형식은 INTERFACE.md I2, I3. 이 스크립트만 `HF_HUB_OFFLINE=0`으로 실행한다 (데이터셋 수 MB만 받는다).
- [ ] 결과: 세 파일과 각 sha256.
- [ ] 검증: 두 번 실행해 sha256이 같다. 테스트가 I2 규칙 (id 유일, label ∈ labels, system 프롬프트 동일, train assistant == label, eval에 assistant 없음)을 확인하고 통과한다.

### X2. 로드 + 스모크 학습 (GPU) → G1
- [ ] 의존: X0, X1, 다운로드 완료, `configs/local.env`
- [ ] 파일: `train/train.py`, `configs/train.yaml`
- [ ] 변경: `HF_HUB_OFFLINE=1`로 로컬 shard1을 `gguf_packed=True, offload_layers="auto"`로 로드. D3, D4 설정의 LoRA. 렌더링은 `enable_thinking=False`, loss는 assistant 토큰만. `max_steps=5`.
- [ ] 결과: status에 로드 시간, s/step (5 step 평균, 첫 step 제외), 최대 VRAM (`torch.cuda.max_memory_allocated`와 `nvidia-smi`), 최대 RAM, step별 loss, 렌더링된 학습 샘플 1개 전문 (마스킹 경계 표시).
- [ ] 검증: 네트워크 다운로드 없이 로드됨. 5 step 모두 loss가 유한값. Claude가 G1에서 로컬/Kaggle과 `max_steps`를 결정한다.

### X2K. Kaggle 대체 학습 (G1이 Kaggle로 판정했을 때만)
- [ ] 의존: G1
- [ ] 파일: `notebooks/kaggle_train.ipynb`
- [ ] 변경: 같은 `train/train.py`와 `configs/train.yaml`을 Kaggle T4 x2에서 실행. quant는 로컬과 같은 `UD-Q4_K_XL`. `UNSLOTH_FP16_INIT_SCALE=8192`를 import 전에 설정. `data/processed/`는 업로드하거나 같은 seed로 다시 만든다 (sha256 일치 확인). Kaggle 안의 모델 다운로드는 허용 (로컬 중복 다운로드가 아님). 병합 GGUF는 만들지 않는다 (용량). 출력: `adapter/`, `adapter_gguf/`, `manifest.json` (`where: "kaggle"`, `merged_gguf: null`).
- [ ] 결과: 내려받은 run 폴더가 `artifacts/runs/<run_id>/`에 있다.
- [ ] 검증: manifest의 `shard1_size_bytes`가 로컬 shard1 크기와 같다. `dataset.eval_sha256`이 로컬 eval.jsonl과 같다.

### X3. 본 학습 (GPU)
- [ ] 의존: G1 (로컬)
- [ ] 파일: `train/train.py`, `configs/train.yaml`
- [ ] 변경: G1에서 정한 `max_steps`로 학습. 학습 전후 eval loss를 `eval.jsonl` 앞 100행 (gold label을 assistant로 붙임)으로 계산.
- [ ] 결과: `artifacts/runs/<run_id>/adapter/`, `train_log.jsonl`.
- [ ] 검증: 마지막 10 step 평균 loss < 처음 10 step 평균 loss. `eval_loss_after < eval_loss_before`. 둘 다 status에 기록.

### X4. 내보내기 + manifest (GPU/RAM) → G3
- [ ] 의존: X3 (또는 X2K 결과에 대해 병합만)
- [ ] 파일: `train/export.py`
- [ ] 변경: `save_pretrained_gguf(save_method="lora", quantization_method="q8_0")` → `adapter_gguf/`. 베이스와 같은 quant로 GGUF→GGUF 병합 → `merged_gguf/`. 16-bit 병합 금지. 병합이 16-bit 사본을 요구하거나 실패하면 `merged_gguf: null`로 두고 이유를 status에 적는다. 마지막에 `manifest.json`을 tmp+rename으로 쓴다.
- [ ] 결과: I4 구조의 run 폴더.
- [ ] 검증: manifest가 `contracts/run_manifest.schema.json`을 통과. 병합 GGUF의 파일 크기와 걸린 시간을 status에 기록.

---

## Antigravity: PolyStrata 서빙과 벤치마크

### A0. PolyStrata 설치 (CPU, 모델 다운로드 금지)
- [ ] 의존: 없음 (`--inspect`는 다운로드 완료 후)
- [ ] 파일: `serve/setup_polystrata.ps1`
- [ ] 변경: `simplexai-labs/PolyStrata`를 `third_party/PolyStrata`에 clone. 미리 빌드된 CUDA 13 `strata-poly` 엔진을 설치한다 (`--build` 하지 않음). 모델은 `--custom-gguf <QWEN4_GGUF_DIR>/<QWEN4_GGUF_SHARD1>`로 지정하고 `--no-start`. `--family qwen4 --model UD-Q4_K_XL`만 주고 실행하면 36GB를 받으니 금지.
- [ ] 결과: `START-HERE.bat --inspect <shard1>` 출력.
- [ ] 검증: inspect가 Qwen4로 인식. `third_party/` 아래에 `.gguf`가 새로 생기지 않음 (`Get-ChildItem -Recurse -Filter *.gguf third_party`).

### A1. 서버 기동 (GPU)
- [ ] 의존: A0, 다운로드 완료
- [ ] 파일: `serve/start_polystrata.ps1`, `serve/stop_server.ps1`
- [ ] 변경: `127.0.0.1:8080`, 문맥 8192, `--kv q8_0`. 8GB용 플래그는 qwen4.md의 RTX 5060 Laptop 측정 설정 (`--cold-q2-lut --tail-skip 4 --defer-rank 4`)에서 시작. 헬스체크 (`GET /v1/models` 또는 `/api/models/current`)가 될 때까지 대기. PID를 `.locks/server.pid`에 저장하고 stop 스크립트는 그 PID만 종료.
- [ ] 결과: 실제 서버 실행 인자 문자열, 헬스체크 응답.
- [ ] 검증: I5 요청 1건이 라벨 형태의 짧은 응답을 낸다. thinking이 꺼진 것을 응답으로 확인하고, 어떤 필드가 동작했는지 status에 기록. 같은 요청 10건을 두 번 보내 결과가 같다 (greedy).

### A2. 평가 하네스 (CPU)
- [ ] 의존: 없음 (픽스처로 개발)
- [ ] 파일: `bench/eval.py`, `tests/bench/test_scoring.py`
- [ ] 변경: `--base-url --eval --labels --out --case --engine --model` 인자. I5대로 요청·채점, I6대로 `predictions.jsonl`, `metrics.json` 작성. 중간에 죽으면 다시 실행했을 때 이미 있는 id는 건너뛴다. 의존성은 표준 라이브러리 우선 (`.venv-bench`).
- [ ] 결과: 픽스처 3행에 대한 결과 폴더 (서버가 뜬 뒤).
- [ ] 검증: 단위 테스트가 채점 규칙 (`<think>` 제거, 정확 일치, valid 판정)을 확인한다. 중간에 끊고 재실행해도 행이 중복되지 않는다.

### A3. 베이스라인 B0 (GPU) → G2
- [ ] 의존: A1, A2, X1
- [ ] 파일: 없음 (산출물만)
- [ ] 변경: `results/B0-polystrata-base/`에 eval 385행. `python polystrata.py benchmark --json`을 두 번 실행해 두 번째를 `speed.json`으로 저장.
- [ ] 결과: `metrics.json`, `speed.json`.
- [ ] 검증: `n == 385`, `eval_sha256`이 실제 파일과 같음. 측정 후 서버 종료와 락 해제 확인.

### A4. 학습본 F1 (GPU)
- [ ] 의존: G3, manifest의 `merged_gguf`가 null이 아님
- [ ] 파일: `serve/start_polystrata.ps1` (모델 경로 인자만 추가)
- [ ] 변경: INTERFACE.md I4의 소비자 확인 3가지 수행. `--inspect`로 병합본 확인 후 `--custom-gguf`로 로드. 병합본에 MTP가 없으면 B0도 `--no-draft`로 다시 재서 속도 조건을 맞춘다. A3와 같은 방식으로 `results/F1-polystrata-<run_id>/`.
- [ ] 결과: `metrics.json`, `speed.json`.
- [ ] 검증: `n == 385`, `eval_sha256`이 B0와 같음.

### A5. llama.cpp 대체 경로 (GPU)
- [ ] 의존: B0L은 A0와 GPU가 빈 시간 (학습과 무관하므로 먼저 돌린다). F2L은 G3, 그리고 A4 실패 또는 `merged_gguf == null`. 병합본이 나올 가능성이 낮아 이 경로가 사실상 주 경로다 (REVIEW R03).
- [ ] 파일: `serve/start_llamacpp.ps1`
- [ ] 변경: Qwen4 지원 (PR #33626 이후) llama.cpp Windows CUDA 12.8+ 또는 13 빌드를 `third_party/llama.cpp`에 받는다 (RTX 50은 sm_120). `llama-server`를 `127.0.0.1:8081`에서, 베이스로 `B0L-llamacpp-base`, `--lora <adapter_gguf>`로 `F2L-llamacpp-<run_id>` 평가.
- [ ] 결과: 두 결과 폴더.
- [ ] 검증: 두 폴더의 `eval_sha256`이 같고 `n == 385`.

### A6. 비교 리포트 → G4
- [ ] 의존: A3, 그리고 A4 또는 A5
- [ ] 파일: `bench/compare.py`
- [ ] 변경: `results/*/metrics.json`, `speed.json`을 읽어 `results/COMPARE.md` 생성. 같은 엔진 쌍마다 정확도, valid_rate, 지연 p50/p95, 차이, 정답 뒤바뀜 수 (틀림→맞음, 맞음→틀림)를 표로. 속도 (prefill/decode tok/s, 최대 VRAM/RAM)는 PolyStrata 행만.
- [ ] 결과: `results/COMPARE.md`.
- [ ] 검증: 표의 숫자가 각 `metrics.json`과 일치. 엔진이 다른 쌍의 차이는 계산하지 않음.

---

## Claude: 설계, 문서, 리뷰

### C0. 설계 문서
- [x] README.md, AGENTS.md, .gitignore, docs/PLAN.md, docs/TASKS.md, docs/INTERFACE.md, contracts/, handoff 문서
- [x] 검증: manifest 스키마와 예시를 jsonschema로 검사 (예시 통과, 절대 경로·필드 누락은 실패)

### G1. 스모크 리뷰 (X0~X2 후)
- [ ] diff와 `docs/status/codex.md` 확인. 렌더링된 학습 샘플의 thinking 비활성과 마스킹 경계 확인.
- [ ] 판정: 로컬 (s/step ≤ 45, OOM 없음) 또는 Kaggle. `max_steps = clamp(floor(5400 / s_per_step), 60, 300)`. status에 기록.
- 12-20: 사용자가 PC를 쓰는 중이라 앱을 닫을 수 없다. 그래서 로컬 측정 없이 Kaggle(X2K)로 정했다. `max_steps`는 Kaggle 스모크의 s/step으로 정한다 (일지 J13).
- 12-20 21:00 개정: 사용자가 오늘 밤 PC를 비운다. 로컬로 돌아간다. G1은 기계적 기준으로 사전 승인한다 (s/step ≤ 180 등, `docs/handoff/night-run.md`). 일지 J16.
- [x] 판정 (12-21 01:06): 사전 승인 기준으로 통과. 로컬 스모크 5 step, 132.35 s/step, R16 3/458 → `max_steps` 60. REVIEW 밤 실행 점검.

### G2. 베이스라인 리뷰 (A0~A3 후)
- [x] 요청 형식이 I5와 같은지, 채점 테스트, B0 수치의 타당성 (valid_rate가 낮으면 thinking 누출부터 의심).
- [x] 판정 (12-20): 조건부 통과. B0 정확도 71.95% (277/385)를 베이스라인으로 쓴다. 조건: REVIEW R07, R08을 고친 뒤 커밋. 속도는 RAM을 비운 뒤 다시 잰다 (R09). 상세는 `docs/REVIEW.md`.
- [x] 재판정 (12-20 20:15): 통과. R07, R08 수정 확인. 속도는 재측정 대신 "작업 중 측정 (하한)"으로 표기한다 (일지 J13). 상세는 REVIEW 후속 점검 1.

### G3. 학습 산출물 리뷰 (X3~X4 후)
- [x] manifest 스키마 검증 직접 실행. 신원 확인 3가지. loss 감소 확인.
- [x] 판정 (12-21 03:10): 통과. eval loss 0.562 → 0.217. 조건: 내보내기 복구 코드를 `train/`으로 옮긴다 (REVIEW R20).

### G4. 최종 리뷰
- [x] COMPARE.md의 수치를 원본 metrics와 대조. 결론이 수치로 뒷받침되는지. README에 실행 명령과 결과 요약 추가.
- [x] 판정 (12-21 03:10): 통과. B0L 68.83% → F2L 77.66% (같은 엔진, 같은 조건). 완성 조건: REVIEW R20 (복구 코드를 `train/`으로), R23 (새 파일 커밋).
