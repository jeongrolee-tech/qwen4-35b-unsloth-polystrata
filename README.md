# qwen4-35b-unsloth-polystrata

Qwen4-35B-A3B 4비트 GGUF (`UD-Q4_K_XL`)에 Unsloth로 LoRA를 학습하고, 로컬 API 서버로 띄워, 같은 평가셋에서 학습 전후를 비교한 실험이다. 장비는 RTX 5060 Laptop 8GB, RAM 32GB 노트북 한 대다.

## 한눈에 보기

| 질문 | 답 (모두 실측) |
|---|---|
| 8GB 노트북에서 35B 모델에 LoRA 학습이 되나? | **된다.** 60 step에 57분, VRAM 최대 5.1 GiB (5,210 MiB) |
| 학습하면 좋아지나? | **정확도 68.83% → 77.66% (+8.83 pp).** 형식이 틀린 답은 7.5%에서 0%로 |
| 무엇이 병목이었나? | VRAM이 아니라 **RAM**. 모델 로드 때 가용 RAM이 19 GiB에서 537 MiB까지 떨어진다 |
| PolyStrata가 있어야 35B가 돌아가나? | 아니다. llama.cpp도 VRAM 3.5 GiB로 돌린다. PolyStrata는 생성 속도가 **2.3배** 빠르지만 LoRA를 싣지 못한다 |
| 결과는 재현되나? | llama.cpp는 두 번 재도 385개 답이 모두 같았다. PolyStrata는 서버를 다시 띄우자 같은 조건에서도 답이 19개 바뀌었다 |

![정확도](docs/assets/fig1_accuracy.png)

- [무엇을 했나](#무엇을-했나)
- [실험 전체 목록](#실험-전체-목록)
- [1. 학습 전후 정확도](#1-학습-전후-정확도)
- [2. 학습 과정](#2-학습-과정)
- [3. 메모리: 병목은 RAM](#3-메모리-병목은-ram)
- [4. 두 엔진 비교: PolyStrata와 llama.cpp](#4-두-엔진-비교-polystrata와-llamacpp)
- [5. 실패와 복구](#5-실패와-복구)
- [실행 방법](#실행-방법)

## 무엇을 했나

**과제.** 은행 고객 문의를 77가지 용건 중 하나로 분류한다 ([banking77](https://huggingface.co/datasets/PolyAI/banking77)). 모델에게 77개 용건 이름의 목록을 주고 이름만 답하게 한다. 평가는 385문장 (용건마다 5개)에서 정답 이름을 글자 그대로 맞힌 비율이다.

| 고객 문의 | 정답 | 학습 전 | 학습 후 |
|---|---|---|---|
| What currencies are accepted for adding money? | `supported_cards_and_currencies` | `fiat_currency_support` ✗ | 정답 ✓ |
| Can I check somewhere if there will be a fee on my payment…? | `card_payment_fee_charged` | `**card_payment_fee_charged**` ✗ (마크다운) | 정답 ✓ |

**모델.** Qwen4-35B-A3B `UD-Q4_K_XL`. 파일 2개, 합계 33.75 GiB로 VRAM (8 GiB)은 물론 RAM 전체 (31.4 GiB)보다도 크다. GGUF 기준 블록 41개 (Unsloth는 디코더 40층으로 센다)마다 전문가 256개가 있고, 토큰 하나에 블록마다 8개만 계산한다 (GGUF 메타데이터).

**학습.** 모델 본체는 고정하고 작은 LoRA 어댑터 (35 MB)만 학습했다.

| 항목 | 값 |
|---|---|
| 데이터 | 학습용 1,200개 (지시문 + 고객 문의 + 정답). 60 step × 4개 = 240개를 실제로 봤다 |
| LoRA | r=16, alpha=16. attention과 Gated DeltaNet 투영에만. 전문가 층은 고정 (전문가까지 하면 VRAM 9.36 GiB가 더 필요) |
| 설정 | batch 1 × grad_accum 4, lr 2e-4, 최대 1,024토큰, seed 3407, bf16 |
| 메모리 배치 | Unsloth `offload_layers="auto"`. 디코더 40층 중 3층만 GPU, 나머지는 RAM과 디스크 |

**8GB에서 돌아간 이유.** 세 가지가 겹쳤다.

1. 토큰마다 모델의 일부 (블록마다 전문가 8/256개, 약 3B 파라미터)만 계산한다.
2. 늘 쓰는 부분 (attention, 공용 층, 캐시)만 GPU에 두고 전문가는 CPU와 RAM에 둔다. llama.cpp는 `--n-cpu-moe 40`으로 정했고, PolyStrata는 시작할 때 스스로 정한다.
3. 모델 파일은 SSD에 둔 채 메모리 매핑으로 필요한 부분만 RAM에 읽는다. RAM이 모자라면 운영체제가 버렸다가 다시 읽는다. 실측: llama.cpp 서버는 RAM 19.9 GiB를 차지한 것처럼 보였지만 전용 메모리는 5.2 GiB였고 나머지는 파일 매핑이었다.

## 실험 전체 목록

"가용 RAM"은 시작할 때 비어 있던 RAM이다. 앱이 열려 있으면 0.5~2.5 GiB, 닫으면 19~20 GiB였다.

| # | 시각 | 실험 | 가용 RAM | 결과 |
|---:|---|---|---:|---|
| 1 | 12-20 01:57 | GGUF 파일 읽기 확인 | | 두 파일에서 64 MiB씩 0.015~0.06초. 모델 파일 접근 정상 |
| 2 | 12-20 01:58 | 1 step 학습 시도 2회 | | 실패. Unsloth가 아직 설치되지 않았다 (환경 준비 전) |
| 3 | 12-20 03:35 | PolyStrata 첫 기동 | 0.49 GiB | thinking 꺼짐 확인. 같은 질문 10개를 두 번: 10/10 같은 답. 시험 3문장 3/3 |
| 4 | 12-20 03:35 | PolyStrata 속도 | 0.49 GiB | 생성 37.4 / 29.0 tok/s (짧은 / 2,959토큰 프롬프트), API 41.7 tok/s |
| 5 | 12-20 14:45 | 로컬 학습 1 step 진단 | 1.8 GiB | **중단.** 27초 만에 가용 RAM 269 MiB, 보호 기준에 걸림. VRAM은 204 MiB만 씀 |
| 6 | 12-20 18:10 | B0: PolyStrata 학습 전 385문장 | 0.49 GiB | 71.95%, 응답 1,675 / 2,308 ms |
| 7 | 12-20 21:00 | B0L: llama.cpp 학습 전 385문장 | 2.5 GiB | 68.83%, 응답 815 / 4,051 ms |
| 8 | 12-21 00:29 | 밤 실행 DryRun 5회 | | GPU 없이 흐름 확인. 실행 전 리뷰로 2건 수정 (R18, R19) |
| 9 | 12-21 00:34 | 스모크 학습 5 step | 19.0 GiB | 로드 1,091초. step 289 → 106초. 속도 기준 (G1) 132초 → 본 학습 60 step |
| 10 | 12-21 01:06 | **본 학습 60 step** | | 로드 1,044초, 학습 3,444초. 평가 loss 0.562 → 0.217. VRAM 최대 5,210 MiB, RAM 최저 537 MiB |
| 11 | 12-21 02:47 | 어댑터 GGUF 내보내기 | | 실패 (Unsloth가 winget으로 OpenSSL 설치 시도). CPU 변환으로 복구, 35 MB. 다시 만들어도 SHA-256 같음 |
| 12 | 12-21 03:00 | **F2L: llama.cpp + LoRA 385문장** | 19.4 GiB | **77.66%**, 형식 100%, 응답 369 / 849 ms. 첫 시도는 한글 경로가 깨져 실패 (R21) |
| 13 | 12-21 03:02 | B0L 재측정 (같은 조건) | 20.5 GiB | 68.83%, 385개 답이 7번 실험과 모두 같음. 응답 358 / 870 ms |
| 14 | 12-21 10:38 | 엔진 비교 첫 시도 | 19.4 GiB | PolyStrata 시작 단계에서 "Access is denied". 원인 미확인, 다시 실행 |
| 15 | 12-21 10:39 | 엔진 비교 (R24) | 19.5 GiB | PolyStrata 73.51%, 응답 516 / 609 ms, 생성 80.7 tok/s. llama.cpp 생성 34.8 tok/s |
| 16 | 12-21 10:54 | PolyStrata 재현성 | 20.4 GiB | 72.99%. 15번과 답 19개가 다름. 응답 505 / 593 ms |

응답 시간은 "중간값 / 느린 쪽 5% (p95)"다. 준비만 하고 실행하지 않은 것: Kaggle T4 학습 (로컬 학습이 성공해서), 병합 GGUF (PolyStrata가 LoRA를 못 실어 llama.cpp `--lora`로 대신).

## 1. 학습 전후 정확도

전후 비교는 같은 엔진 (llama.cpp), 같은 평가셋 해시, 같은 요청 설정 (greedy, thinking 끔)에서만 한다.

| 경우 | 엔진 | 정확도 (엄격) | 형식이 맞는 비율 | 마크다운을 벗긴 정확도 (참고) | 응답 시간 |
|---|---|---:|---:|---:|---:|
| B0L 학습 전 | llama.cpp | 68.83% (265) | 92.47% | 72.73% (280) | 358 / 870 ms |
| **F2L 학습 후** | llama.cpp + LoRA | **77.66% (299)** | **100%** | 77.66% (299) | 369 / 849 ms |
| B0 학습 전 | PolyStrata | 73.51% (283), 재실행 72.99% (281) | 99.22% | 73.77% (284) | 516 / 609 ms |

![학습 후 바뀐 답](docs/assets/fig2_changes.png)

- 학습은 형식과 분류를 둘 다 고쳤다. 마크다운을 벗기고 채점해도 +4.94 pp다.
- 학습 전 llama.cpp의 형식 오류 29개 중 23개가 `**라벨**` 같은 마크다운이었다.
- 같은 모델인데 학습 전 정확도가 PolyStrata에서 더 높다. 채팅 템플릿 처리 같은 엔진 차이로 보인다 (추정). 엔진이 다르면 정확도를 서로 빼지 않는다.

## 2. 학습 과정

![학습 곡선](docs/assets/fig3_training.png)

- step별 loss는 예시 4개의 평균이라 출렁인다. 이동 평균은 1.0 근처에서 0.1~0.2로 내려왔다.
- 학습에 쓰지 않은 평가셋 100개의 loss도 0.562에서 0.217로 내려갔다.
- 스모크의 step 시간 (2~5 step 평균 132초)으로 본 학습 step 수를 정했다. 공식대로면 90분 예산에 40 step이지만 최소값 60을 적용했다. 실제로는 step 9부터 대부분 47초여서 57분에 끝났다.

## 3. 메모리: 병목은 RAM

![밤 실행 메모리](docs/assets/fig4_night_memory.png)

![시작 RAM 비교](docs/assets/fig5_ram_at_start.png)

| 측정 | 값 |
|---|---|
| 학습 VRAM 최대 | 5,210 MiB = 5.1 GiB (PyTorch 할당 5,054 MiB). 전체 8 GiB의 64% |
| 학습 모델 로드 중 가용 RAM 최저 | 537 MiB. 보호 기준 512 MiB보다 25 MiB 높았다 |
| 학습 중 가용 RAM | 약 7~10 GiB (위 그림) |
| 앱을 켠 채 학습 진단 | 시작 1.8 GiB → 27초 만에 269 MiB, 중단 |
| llama.cpp 서버 | VRAM 3.5 GiB. RAM은 전용 5.2 GiB + 모델 파일 매핑 |
| PolyStrata 서버 | VRAM 7.1 GiB, 시스템 RAM 최대 22~24 GiB (앱을 닫은 상태) |

- 평가 (추론)는 앱이 열려 있어도 끝까지 돌았다 (실측). 대신 느려졌다 (4장). 모델 파일에서 읽어 둔 부분은 운영체제가 버렸다가 다시 읽을 수 있어서로 본다 (추정).
- 학습은 앱을 닫아야 했다 (실측). 계산 중간값, 기울기, 최적화 상태처럼 버릴 수 없는 전용 메모리가 더 필요해서로 본다 (추정).

## 4. 두 엔진 비교: PolyStrata와 llama.cpp

![엔진 속도](docs/assets/fig6_engine_speed.png)

| 항목 (학습 전 모델) | PolyStrata 앱 열림 | PolyStrata 앱 닫힘 | llama.cpp 앱 열림 | llama.cpp 앱 닫힘 |
|---|---:|---:|---:|---:|
| 생성 속도, 같은 API 벤치마크 (128토큰) | 41.7 tok/s | **80.7 tok/s** | 재지 않음 | 34.8 tok/s |
| 생성 속도, PolyStrata 자체 벤치마크 (짧은 / 2,959토큰) | 37.4 / 29.0 tok/s | 78.2 / 78.0 tok/s | | |
| 385문장 응답 시간 (중간값 / 느린 쪽 5%) | 1,675 / 2,308 ms | 516 / 609 ms | 815 / 4,051 ms | **358** / 870 ms |
| VRAM 최대 | 6.8 GiB | 7.1 GiB | | 3.5 GiB |
| LoRA 적재 | 못 함 | 못 함 | `--lora` | `--lora` |
| 같은 조건 재실행 시 답 | | 19개 다름 | | **모두 같음** |

- 긴 답을 만들 때는 PolyStrata가 2.3배 빠르다. 분류 답은 3~6토큰이라 응답 시간에는 차이가 작고, 중간값은 llama.cpp가 오히려 짧다.
- 앱이 열린 상태의 수치만 보면 PolyStrata 응답이 llama.cpp의 2배로 느려 보였다. 조건을 맞추자 결론이 뒤집혔다.
- PolyStrata는 서버를 띄울 때마다 RAM, VRAM, PCIe 속도를 재서 전문가 배치를 다시 정한다 (엔진 로그). 배치가 바뀌면 계산 경로가 바뀌어 greedy 답도 바뀐다 (추정). 한 번 띄운 서버 안에서는 같은 질문 10개가 같은 답을 냈다 (3번 실험).

| PolyStrata 서버 시작 | 가용 RAM | VRAM의 전문가 | RAM 우선 예산 | PCIe 측정 → 전문가 교체 수 | 정확도 |
|---|---:|---:|---:|---:|---:|
| 12-20 (6번) | 0.49 GiB | 1,757 / 10,496 | 1,024 MiB | | 71.95% |
| 12-21 10:39 (15번) | 19.5 GiB | 1,700 / 10,496 | 7,973 MiB | 3.6 GB/s → 8 | 73.51% |
| 12-21 10:54 (16번) | 20.4 GiB | 1,730 / 10,496 | 8,697 MiB | 28.2 GB/s → 36 | 72.99% |

결론: 속도는 PolyStrata, 학습 전후 비교는 LoRA를 싣고 결과가 재현되는 llama.cpp. 상세는 [docs/REVIEW.md](docs/REVIEW.md) R24.

## 5. 실패와 복구

모델이나 학습 코드가 아니라 경계 (셸, 패키지 설치, 문자 인코딩, 메모리)에서 실패했다. 학습 코드는 첫 실행에서 끝까지 갔다.

| 실패 | 원인 | 복구 | 기록 |
|---|---|---|---|
| 앱을 켠 채 학습 진단이 27초 만에 중단 | 가용 RAM 1.8 GiB로 시작 | 밤에 앱을 닫고 실행 (19 GiB) | J12, J16 |
| 실행 전 발견: PowerShell 5.1이 stderr 첫 줄에서 예외 | `$ErrorActionPreference='Stop'` + 외부 명령 stderr | stderr를 따로 받는 함수로 교체 | R18 |
| 실행 전 발견: 5시간 상한이 실제 단계 합보다 짧음 | 로드 2회와 평가를 빼고 계산 | 6시간으로 조정 | R19 |
| 어댑터 GGUF 내보내기 실패 | Unsloth가 llama.cpp 소스가 없자 winget으로 설치 시도 | llama.cpp 소스를 받아 CPU로 변환. `train/export_only.py`로 재현 | R20 |
| F2L 첫 시도 실패 | 한글 경로가 PowerShell 5.1에서 CP949로 깨짐 | 출력 인코딩을 UTF-8로 고정 | R21 |
| B0L과 F2L의 응답 시간이 다른 조건 | B0L만 앱이 열린 상태 | 같은 조건으로 재측정, 답 385개 동일 | R22 |
| 엔진 비교 첫 시도 "Access is denied" | 미확인 | 바로 다시 실행해 성공 | R24 |

어댑터를 GGUF 변환보다 먼저 저장해 둔 덕분에, 내보내기가 실패해도 다시 학습하지 않았다. 과정 전체는 [작업 일지](docs/claude-code-journal.md) J17, J18에 있다.

## 실행 방법

1. `configs/local.env.example`을 `configs/local.env`로 복사하고 `QWEN4_GGUF_DIR`을 채운다.
2. 가상환경을 만든다. 학습은 `.venv-train` (`train/setup_env.ps1`, `train/requirements.txt`), 평가는 `.venv-bench` (`bench/requirements.txt`). llama.cpp 바이너리는 `third_party/llama.cpp`, 소스는 `third_party/llama.cpp-src` (어댑터 변환용)에 둔다.
3. 데이터를 만든다: `.venv-train\Scripts\python -B train\prepare_data.py --csv-dir <banking77 CSV 폴더>`.
4. 무거운 앱을 닫는다 (가용 RAM 16 GiB 이상). 학습부터 비교까지 한 번에 돌린다.

   ```powershell
   .\train\run_night.ps1; .\serve\run_night_eval.ps1
   ```

   - 앞 스크립트: 스모크 5 step → 속도 기준 (G1) → 본 학습 → 어댑터 GGUF와 `artifacts/runs/<run_id>/manifest.json`.
   - 뒤 스크립트: B0L (이미 있으면 건너뜀) → manifest를 검증한 최신 run으로 F2L → `results/COMPARE.md`.
   - 둘 다 `-DryRun`으로 GPU 없이 흐름만 확인할 수 있다.
5. 이미 학습한 run의 어댑터 GGUF만 다시 만들 때: `.venv-train\Scripts\python -B train\export_only.py <run_id>`.
6. 엔진 속도 비교: `.\serve\run_r24_bench.ps1` (가용 RAM 19 GiB 미만이면 시작하지 않는다).
7. 이 문서의 그래프: `py -3.12 -m venv .venv-docs`, `.venv-docs\Scripts\pip install matplotlib`, `.venv-docs\Scripts\python -B docs\assets\figures.py`. 원본 산출물이 없으면 `docs/assets/figure_data.json`으로 그린다.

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

설계 근거와 호환성 검토는 [docs/PLAN.md](docs/PLAN.md)에 있다. 학습이 로컬에서 안 될 때를 위해 Kaggle T4 x2 노트북 (`notebooks/`)도 준비했지만 쓰지 않았다.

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
    ├── assets/          README 그래프, 그래프 스크립트와 데이터
    ├── PLAN.md          호환성 검토, 설계 결정, 일정, 리스크
    ├── TASKS.md         에이전트별 작업, 담당 파일, 검증
    ├── INTERFACE.md     학습↔추론 인터페이스
    ├── REVIEW.md        코드 리뷰 (발견 사항, 게이트 판정)
    ├── claude-code-journal.md  결정·이슈·변경 이유 일지
    ├── handoff/         Codex, Antigravity 작업 지시문
    └── status/          에이전트별 진행 로그
```

## 에이전트 역할

| 에이전트 | 역할 |
|---|---|
| Claude Code | 설계, 문서, 인터페이스, 코드 리뷰 (게이트 G1~G4) |
| Codex | Unsloth 학습 파이프라인 (`train/`) |
| Antigravity | PolyStrata · llama.cpp 서빙과 벤치마크 (`serve/`, `bench/`) |

하드웨어: Windows 11, RTX 5060 Laptop 8GB, RAM 32GB. 학습과 서버를 동시에 돌릴 수 없어서 GPU 작업은 하나씩 한다 ([AGENTS.md](AGENTS.md) GPU 락).

## 참고 문서

- [Unsloth: GGUF training](https://unsloth.ai/docs/get-started/fine-tuning-llms-guide/gguf-training)
- [Unsloth: Qwen4 train](https://unsloth.ai/docs/models/qwen4/train)
- [PolyStrata: Qwen4](https://github.com/simplexai-labs/PolyStrata/blob/main/docs/models/qwen4.md)
- [banking77 (CC BY 4.0)](https://huggingface.co/datasets/PolyAI/banking77)
