# PLAN: Qwen4-35B-A3B LoRA (Unsloth) → PolyStrata 서빙 → 전후 비교

작성 2026-12-20. 작업 순서와 체크리스트는 `docs/TASKS.md`, 파일 형식은 `docs/INTERFACE.md`.

## 1. 목표와 성공 기준

하루 안에 Qwen4-35B-A3B 4bit GGUF에 LoRA 하나를 학습하고, 같은 평가셋과 같은 엔진에서 학습 전후 정확도를 비교한다.

| 등급 | 기준 |
|---|---|
| 필수 | 같은 엔진에서 베이스와 학습본의 eval 정확도 (B0↔F1, 또는 B0L↔F2L). `manifest.json`. `results/COMPARE.md`. |
| 권장 | PolyStrata에서 베이스와 병합본의 속도 비교 (decode tok/s, prefill tok/s, 최대 VRAM). |
| 권장 | 학습 쪽 eval loss 전후 (서빙과 무관한 두 번째 신호). |

## 2. 기술 호환성 검토

출처: [Unsloth GGUF training](https://unsloth.ai/docs/get-started/fine-tuning-llms-guide/gguf-training), [Unsloth Qwen4 train](https://unsloth.ai/docs/models/qwen4/train), [PolyStrata qwen4.md](https://github.com/simplexai-labs/PolyStrata/blob/main/docs/models/qwen4.md) (README, INSTALL, BACKENDS 포함). 2026-12-20에 읽음.
표기: **공식 실측** = 문서에 측정값 있음, **공식 주장** = 문서가 된다고만 함, **미검증** = 문서에 없음.

| 항목 | 판정 | 근거 |
|---|---|---|
| Unsloth가 GGUF를 직접 학습 | 가능 (공식 주장) | `FastLanguageModel.from_pretrained(model_name="unsloth/Qwen4-35B-A3B-GGUF", gguf_file="UD-Q4_K_XL/...-00001-of-00002.gguf", gguf_packed=True, offload_layers="auto")`. 베이스는 패킹된 채 고정, LoRA만 학습. `transformers>=5.18`, `gguf>=0.17.0` 필요. |
| 8GB VRAM + 32GB RAM에서 UD-Q4_K_XL 학습 | 가능 (공식 주장), 8GB 실측값 없음 | "UD-Q4_K_XL fits on 8GB VRAM + 32GB RAM with attention LoRA and Auto offload". 예상 VRAM 5~6GB (attention LoRA, 1024 토큰). 문서의 최저 실측은 T4에서 UD-IQ1_S 12.4GB, 14.5 s/step. |
| 로컬 경로의 GGUF 로드 | 미검증 | 문서 예시는 모두 Hub repo + repo 내부 경로. 로컬 경로가 안 되면 36GB를 다시 받으려 할 수 있다. `HF_HUB_OFFLINE=1`로 막고 X2에서 먼저 확인. |
| 네이티브 Windows 학습 | 가능하나 위험 | Unsloth 문서의 GPU 표에 Windows 11 RTX 5090 행이 있고 Linux보다 느리다. 이 PC에는 WSL Ubuntu가 없다 (docker-desktop만 있음). |
| 전문가(expert) LoRA | 하루 범위에서 제외 | `target_parameters=["gate_up_proj","down_proj"]`로 가능하지만 메모리가 더 든다. 기본 레시피는 전문가 고정. |
| PolyStrata로 Qwen4 UD-Q4_K_XL 서빙 (RTX 5060 Laptop 8GB / 32GB) | 가능 (공식 실측, 같은 기종) | 8K 문맥에서 60.3~68.2 tok/s, VRAM 6,132 MiB (`--cold-q2-lut --tail-skip 4 --defer-rank 4`). RAM floor 32GB라 여유가 없다. |
| NVIDIA 드라이버 | 충족 | PolyStrata CUDA 13 엔진은 580 이상 필요. 이 PC는 592.01 (`nvidia-smi`로 확인). |
| PolyStrata OpenAI 호환 API | 가능 | `http://127.0.0.1:8080/v1`, `/v1/chat/completions`. |
| PolyStrata LoRA 로딩 | 미지원 (미검증) | qwen4.md, INSTALL, BACKENDS, README 어디에도 LoRA 플래그가 없다. → 학습본은 병합 GGUF로 올린다. |
| 병합 GGUF를 PolyStrata에 올리기 | 미검증 | `--custom-gguf <path>`로 직접 만든 GGUF를 받는다. 병합본에 MTP 헤드와 PLE 샤드 구조가 남는지는 모른다. `START-HERE.bat --inspect <file>`로 먼저 확인. MTP가 없으면 `--no-draft`. |
| Unsloth GGUF→GGUF 병합 | 가능 (공식 주장) | `quantization_method`가 원본 quant와 같으면 16-bit 사본 없이 병합. 분할 GGUF와 offload 상태에서도 된다고 한다. 낮은 비트로 재양자화하면 작은 LoRA가 지워질 수 있다는 경고가 있다. |
| llama.cpp `--lora` (대체 경로) | 가능 (공식 실측) | Unsloth 어댑터 GGUF (q8_0)와 llama.cpp perplexity 차이 0.14% 이내. Qwen4 지원은 llama.cpp PR #33626부터. |
| Colab 무료 T4 | 부적합 | UD-IQ1_S, UD-IQ2_XXS만 들어간다. 2비트로 학습한 어댑터는 로컬 UD-Q4_K_XL에 맞지 않는다. |
| Kaggle T4 x2 | 대체 경로로 적합 | 공식 UD-Q4_K_XL 노트북이 있다. T4는 fp16이라 `UNSLOTH_FP16_INIT_SCALE=8192` 권장 (Unsloth 2026.12.9 이상). |
| 학습과 서버 동시 실행 | 불가 | 둘 다 RAM 32GB 가까이 쓴다. GPU 작업은 한 번에 하나 (AGENTS.md GPU 락). |
| 디스크 | 충분 | C: 여유 약 402GB. 베이스 약 36GB + 병합본 약 36GB. |

## 3. 설계 결정

| ID | 결정 | 이유 |
|---|---|---|
| D1 | 베이스 quant는 `UD-Q4_K_XL` 하나. 학습과 서빙이 같은 파일을 쓴다. | 두 문서 모두 32GB RAM 기준 권장 quant. 어댑터는 학습한 파일에 맞춰진다. 다른 4bit를 받았다면 `QWEN4_QUANT`만 바꾼다. |
| D2 | 과제는 banking77 의도 분류 (77 라벨). | 정답이 라벨 하나라 정확도가 객관적이다. 문장이 짧아 시퀀스가 1024 토큰 안에 들어간다. Unsloth 예제의 라우팅 과제와 같은 형태다. 베이스도 라벨 목록을 받으므로 개선 여지가 측정된다. |
| D3 | LoRA는 attention + Gated DeltaNet (`q_proj, k_proj, v_proj, o_proj, in_proj_qkv, in_proj_z, out_proj`), r=16, alpha=16, dropout=0. 전문가, router, engram, vision은 고정. | 8GB에서 문서가 보장하는 유일한 구성. |
| D4 | 하이퍼파라미터는 Unsloth 레시피 그대로: batch 1, grad_accum 4, lr 2e-4, warmup 5, `adamw_8bit`, weight_decay 0.001, seed 3407, max_seq_length 1024. `max_steps`만 X2에서 잰 s/step으로 정한다: `clamp(floor(5400 / s_per_step), 60, 300)` (학습 90분 예산). | 하루에 스윕은 못 한다. 한 번 제대로 돌린다. |
| D5 | thinking 모드는 학습과 평가 모두 끈다. | 라벨 하나를 내는 과제다. thinking이 켜지면 지연만 늘고 형식이 흔들린다. |
| D6 | 학습본은 PolyStrata에 병합 GGUF로 올린다 (F1). 안 되면 llama.cpp에서 베이스와 어댑터를 둘 다 돌린다 (B0L, F2L). | PolyStrata는 LoRA 로딩을 문서화하지 않았다. 정확도는 같은 엔진끼리만 비교한다. |
| D7 | 평가 클라이언트는 엔진을 모른다. OpenAI 호환 `/v1/chat/completions`만 쓰고 base URL만 바꾼다. | 엔진이 바뀌어도 하네스는 그대로다. |
| D8 | 학습 결과는 `manifest.json` 하나로 넘긴다. manifest가 있어야 완료다. | 두 에이전트가 서로의 코드를 몰라도 된다. 미완성 run을 잘못 쓰는 일을 막는다. |
| D9 | 진행 보고는 에이전트별 파일 (`docs/status/<agent>.md`). 공유 파일에 같이 쓰지 않는다. | 동시 편집 충돌을 없앤다. 유일한 진짜 공유 자원인 GPU만 락으로 직렬화한다. |

## 4. 일정 (T0 = 모델 다운로드 완료 + `configs/local.env` 작성)

GPU는 한 번에 한 에이전트만 쓴다. GPU를 기다리는 동안 CPU 작업을 한다.

| 슬롯 | 대략 시간 | GPU 사용 | GPU 작업 | 같은 시간의 CPU 작업 | 게이트 |
|---|---|---|---|---|---|
| 0 | T0 전 ~ T0+1h | 없음 | | Codex X0 환경, X1 데이터 / Antigravity A0 설치, A2 하네스 (픽스처) | |
| 1 | +1h ~ +2h | Codex | X2 로드 + 5 step 스모크 | Antigravity A2 마무리, 서버 스크립트 | G1 |
| 2 | +2h ~ +3h | Antigravity | A1 서버, A3 베이스라인 B0 + 속도 | Codex: 로컬 불가면 X2K Kaggle 시작 | G2 |
| 3 | +3h ~ +5h | Codex | X3 본 학습 (≤90분), X4 내보내기·병합 | Antigravity A6 비교 스크립트, A5 준비 | G3 |
| 4 | +5h ~ +6h | Antigravity | A4 F1 평가 + 속도 (실패 시 A5) | Codex 테스트 정리 | |
| 5 | +6h ~ +7h | 없음 | | A6 COMPARE.md, Claude 리뷰, README 갱신 | G4 |

스모크(X2)를 베이스라인보다 먼저 하는 이유: 로컬 학습 가능 여부가 가장 큰 불확실성이다. 일찍 알면 Kaggle로 넘어가도 시간이 남고, 그동안 로컬 GPU는 베이스라인에 쓴다.

G1 판정: s/step ≤ 45이고 OOM이 없으면 로컬. 아니면 Kaggle T4 x2 (X2K).

## 5. 리스크와 대응

| 리스크 | 신호 | 대응 |
|---|---|---|
| Unsloth가 로컬 GGUF 경로를 못 읽고 다시 받으려 함 | `HF_HUB_OFFLINE=1`에서 연결 에러 | 다운로드 금지 유지. `model_name`에 로컬 폴더를 주는 방식 등을 시도하고, 안 되면 사용자에게 묻는다. |
| 네이티브 Windows에서 Triton/커널 실패 (sm_120) | import 또는 첫 step 에러 | Unsloth Windows 설치 문서대로 재시도 1회. 그래도 안 되면 Kaggle (X2K). |
| RAM 32GB 부족, 스왑 | s/step 급증, 디스크 100% | 학습·서빙 중에는 다른 무거운 앱을 닫는다. PolyStrata는 `--ram-experts-mib`로 상한. |
| PolyStrata가 병합 GGUF를 못 읽음 | `--inspect` 실패 또는 로드 에러 | A5: llama.cpp에서 B0L, F2L. |
| 병합 재양자화가 LoRA를 지움 | F1 정확도가 B0와 같고 eval loss는 크게 개선 | A5로 어댑터 경로(F2L)를 확인한다. 어댑터 경로를 정답으로 본다. |
| 출력에 thinking이 섞임 | `valid_rate` 낮음, 지연 큼 | A1에서 thinking 끄는 필드를 확인. 채점은 `<think>` 블록을 지운다. |
| Kaggle 학습본과 로컬 베이스 불일치 | manifest `shard1_size_bytes`가 로컬과 다름 | 같은 repo·quant로 다시 학습. 불일치 run은 쓰지 않는다. |
| PolyStrata 설치가 모델을 받음 | 설치 중 수십 GB 다운로드 | 반드시 `--custom-gguf`로 기존 파일 지정. 다운로드가 시작되면 중단. |

## 6. 범위 밖 (오늘 안 함)

전문가 LoRA, thinking 모드 학습, vision, GRPO/RL, 하이퍼파라미터 스윕, 긴 문맥, MTP drafter 재학습, WikiText perplexity, Docker, 원격 공개 (`0.0.0.0`), git push.

## 7. 미해결 질문

1. ~~모델을 어디에 받고 있는지, 어떤 quant인지.~~ 해소: UD-Q4_K_XL, 경로는 `configs/local.env` (Codex 보고, 12-20).
2. 로컬 경로 GGUF를 Unsloth가 읽는지 (X2에서 확인).
3. 병합 GGUF가 PolyStrata에서 열리는지 (A4에서 확인).
4. ~~PolyStrata에서 thinking을 끄는 요청 필드.~~ 해소: `chat_template_kwargs: {"enable_thinking": false}` (Antigravity A1 실측, 12-20).

결정과 이슈의 경과는 `docs/claude-code-journal.md`에 있다.
