# qwen4-35b-unsloth-polystrata

Qwen4-35B-A3B 4bit GGUF (`UD-Q4_K_XL`)에 Unsloth로 LoRA를 학습하고, PolyStrata로 로컬 API 서버를 띄워, 같은 평가셋에서 학습 전후 성능을 비교하는 하루짜리 실험이다.

> 상태 (12-21): RTX 5060 Laptop 8GB에서 학습을 마쳤다. 같은 llama.cpp 서버로 학습 전후를 비교했고 정확도가 68.83%에서 77.66%로 올랐다. 같은 조건에서 PolyStrata의 생성 속도는 llama.cpp의 2.3배였다. 리뷰는 `docs/REVIEW.md`, 진행 상황은 `docs/status/`에 있다.

## 결과

평가셋은 banking77 385행 (라벨당 5행)이다. 요청은 greedy (`temperature=0`), thinking 끔이다. 전후 비교는 같은 엔진 (llama.cpp, 베이스 + `--lora`)과 같은 평가셋 해시에서만 한다.

| 경우 | 엔진 | 정확도 (엄격) | 형식이 맞는 비율 | 마크다운을 벗긴 정확도 (참고) | 지연 p50 / p95 |
|---|---|---:|---:|---:|---:|
| B0L 학습 전 | llama.cpp | 68.83% (265) | 92.47% | 72.73% (280) | 358 / 870 ms |
| **F2L 학습 후** | llama.cpp + LoRA | **77.66% (299)** | **100%** | 77.66% (299) | 369 / 849 ms |
| B0 학습 전 | PolyStrata | 73.51% (283), 재실행 72.99% (281) | 99.22% | | 516 / 609 ms |

- 바뀐 답은 틀림→맞음 41건, 맞음→틀림 7건이다. 고친 41건 중 12건은 형식 (`**라벨**` 같은 마크다운)만, 29건은 분류 자체를 고쳤다.
- 지연은 모두 앱을 닫은 같은 조건 (가용 RAM 19 GiB 이상)에서 쟀다. LoRA를 붙여도 지연은 거의 같다.
- B0L을 두 번 재 385개 예측이 모두 같았다 (greedy 재현성).
- PolyStrata는 LoRA를 싣지 못해서 학습본은 llama.cpp로만 평가했다. 엔진이 다르면 정확도를 서로 빼지 않는다.

엔진 속도 (학습 전 모델, 앱을 닫은 같은 조건, 12-21 실측):

| 항목 | PolyStrata | llama.cpp |
|---|---:|---:|
| 생성 속도 (같은 API 벤치마크, 128토큰, 4회 평균) | **80.7 tok/s** | 34.8 tok/s |
| 생성 속도 (PolyStrata 자체 벤치마크, 33 / 2,959토큰 프롬프트) | 78.2 / 78.0 tok/s | |
| 분류 385행 지연 p50 / p95 | 516 / 609 ms | **358** / 870 ms |
| VRAM 최대 | 7.1 GiB | 3.5 GiB |

- 긴 답을 만들 때는 PolyStrata가 2.3배 빠르다. 분류 답은 3~6토큰이라 생성 속도의 차이가 지연에 거의 드러나지 않는다. 지연 중간값은 llama.cpp가, 느린 꼬리 (p95)는 PolyStrata가 짧다.
- 앱이 열린 상태 (가용 RAM 0.49 GiB)에서 PolyStrata는 생성 37.4 tok/s, 지연 중간값 1,675 ms였다. 같은 엔진이 RAM 상태만으로 2배 넘게 느려졌다.
- PolyStrata는 같은 조건에서 greedy로 두 번 돌려도 답 19개가 달랐다 (73.51%, 72.99%). 앱이 열린 상태의 71.95%와 비교했을 때 바뀐 31개도 대부분 이 흔들림으로 설명된다. PolyStrata는 서버를 띄울 때마다 RAM, VRAM, PCIe 측정값을 보고 VRAM에 둘 전문가 수와 RAM 예산을 다시 정한다. 같은 조건에서도 1,700개와 1,730개로 달랐다 (엔진 로그). llama.cpp는 두 번 재도 385개가 모두 같았다. 학습 전후 비교에는 결과가 재현되는 엔진이 필요해서, llama.cpp로 비교한 것이 맞는 선택이었다.

학습 (run `20261221-0034-night-09842198`, 실측):

| 항목 | 값 |
|---|---|
| 설정 | LoRA r=16, alpha=16, attention과 Gated DeltaNet 투영만 (전문가 고정), batch 1 × grad_accum 4, lr 2e-4, seed 3407 |
| step | 60 (스모크 132 s/step으로 정함). 실제로는 step 11부터 47~54초 |
| 학습 시간 | 3,444초. 모델 로드는 한 번에 약 18분 |
| loss | 학습 0.710 (step 1~10 평균) → 0.129 (step 51~60), eval 0.562 → 0.217 |
| 메모리 | VRAM 최대 5,210 MiB. 디코더 40층 중 GPU 3층, 나머지는 RAM과 디스크. 로드 중 가용 RAM 최저 537 MiB |
| 어댑터 | `adapter-q8_0.gguf` 35 MB, 텐서 200개 |

무거운 앱을 모두 닫아 가용 RAM을 19 GiB 넘게 만든 상태였다. 앱이 열려 있으면 로드 중에 RAM 보호 기준 (512 MiB)에 걸린다.

## 흐름

```
PolyAI/banking77 ─► train/prepare_data.py ─► data/processed/{labels.json, train.jsonl, eval.jsonl}
                                                  │                          │
베이스 GGUF (configs/local.env)                    ▼                          │
   ├─► train/ (Unsloth GGUF LoRA) ─► artifacts/runs/<run_id>/                │
   │                                 adapter, adapter_gguf, manifest.json    │
   │                                        │ adapter_gguf (manifest 검증 후) │
   ├─► serve/ llama.cpp (127.0.0.1:8081/v1) ◄┘  B0L: 베이스, F2L: --lora      │
   └─► serve/ PolyStrata (127.0.0.1:8080/v1)    B0: 베이스만                  │
                    │                                                         │
                 bench/eval.py ◄──────────────────────────────────────────────┘
                    └─► results/<eval_id>/ ─► bench/compare.py ─► results/COMPARE.md
```

- **과제**: banking77 의도 분류 (77 라벨). 정답이 라벨 하나라 정확도(정확 일치)로 전후를 비교한다.
- **학습**: attention + Gated DeltaNet LoRA (r=16). 전문가(expert)는 고정. `offload_layers="auto"`로 8GB VRAM + 32GB RAM에 맞춘다.
- **서빙**: 베이스는 PolyStrata `strata-poly`로도 올린다 (B0). PolyStrata는 LoRA를 싣지 못하고 병합본도 만들지 않았다. 그래서 전후 비교는 llama.cpp `--lora`로 베이스 (B0L)와 학습본 (F2L)을 같은 서버 설정에서 돌린다.
- **학습이 로컬에서 안 되면**: Kaggle T4 x2에서 같은 `UD-Q4_K_XL`로 학습한다. Colab 무료 T4는 2비트 quant만 들어가서 로컬 모델과 맞지 않는다.

설계 근거와 호환성 검토는 [docs/PLAN.md](docs/PLAN.md)에 있다.

## 하드웨어

Windows 11, RTX 5060 Laptop 8GB, RAM 32GB. 학습과 서버를 동시에 돌릴 수 없어서 GPU 작업은 하나씩 한다 ([AGENTS.md](AGENTS.md) GPU 락).

## 디렉토리

```
.
├── AGENTS.md            모든 에이전트 공통 규칙 (먼저 읽기)
├── CLAUDE.md            Claude Code용, AGENTS.md를 불러온다
├── configs/             local.env.example (모델 경로), train.yaml, serve 설정
├── contracts/           학습↔추론 계약: manifest 스키마, 샘플 데이터
├── data/processed/      labels.json, train.jsonl, eval.jsonl
├── train/               Unsloth 학습, 내보내기 (Codex)
├── serve/               PolyStrata / llama.cpp 서버 스크립트 (Antigravity)
├── bench/               평가, 속도 측정, 비교 리포트 (Antigravity)
├── results/             평가 결과, COMPARE.md
├── artifacts/runs/      학습 산출물 (git 제외)
├── third_party/         PolyStrata, llama.cpp 설치 (git 제외)
└── docs/
    ├── PLAN.md          호환성 검토, 설계 결정, 일정, 리스크
    ├── TASKS.md         에이전트별 작업, 담당 파일, 검증
    ├── INTERFACE.md     학습↔추론 인터페이스
    ├── REVIEW.md        코드 리뷰 (발견 사항, 게이트 판정, 실행 순서)
    ├── claude-code-journal.md  결정·이슈·변경 이유 일지 (회고, 면접 준비용)
    ├── handoff/         Codex, Antigravity 작업 지시문
    └── status/          에이전트별 진행 로그
```

## 시작하기

1. 모델 다운로드가 끝나면 `configs/local.env.example`을 `configs/local.env`로 복사하고 `QWEN4_GGUF_DIR`을 채운다.
2. 가상환경을 만든다. 학습은 `.venv-train` (`train/setup_env.ps1`, `train/requirements.txt`), 평가는 `.venv-bench` (`bench/requirements.txt`). llama.cpp 바이너리는 `third_party/llama.cpp`에 둔다.
3. 데이터를 만든다: `.venv-train\Scripts\python -B train\prepare_data.py --csv-dir <banking77 CSV 폴더>`.
4. 무거운 앱을 닫는다 (가용 RAM 16 GiB 이상). 학습부터 비교까지 한 번에 돌린다.

   ```powershell
   .\train\run_night.ps1; .\serve\run_night_eval.ps1
   ```

   - 앞 스크립트: 스모크 5 step → 속도 기준 (G1) → 본 학습 → 어댑터 GGUF와 `artifacts/runs/<run_id>/manifest.json`.
   - 뒤 스크립트: B0L (이미 있으면 건너뜀) → manifest를 검증한 최신 run으로 F2L → `results/COMPARE.md`.
   - 둘 다 `-DryRun`으로 GPU 없이 흐름만 확인할 수 있다.
5. 알려진 문제: 어댑터 GGUF 내보내기는 llama.cpp 소스 폴더가 필요하다. 이번 실행은 내보내기에서 멈춰 수동으로 복구했고, 이 복구를 학습 코드에 넣는 중이다 (REVIEW R20).

## 에이전트 역할

| 에이전트 | 역할 |
|---|---|
| Claude Code | 설계, 문서, 인터페이스, 코드 리뷰 (게이트 G1~G4) |
| Codex | Unsloth 학습 파이프라인 (`train/`) |
| Antigravity | PolyStrata 서빙과 벤치마크 (`serve/`, `bench/`) |

## 참고 문서

- [Unsloth: GGUF training](https://unsloth.ai/docs/get-started/fine-tuning-llms-guide/gguf-training)
- [Unsloth: Qwen4 train](https://unsloth.ai/docs/models/qwen4/train)
- [PolyStrata: Qwen4](https://github.com/simplexai-labs/PolyStrata/blob/main/docs/models/qwen4.md)
- [banking77 (CC BY 4.0)](https://huggingface.co/datasets/PolyAI/banking77)
