# PolyStrata 서빙 · Qwen4-35B-A3B 추론 가이드

공식 문서 확인 기준:
- PolyStrata `docs/models/qwen4.md` (`third_party/PolyStrata/docs/models/qwen4.md`) 및 소스 코드 (`terminal/setup.py`, `terminal/serve/frontend.py`, `engine/src/poly/`)
- OpenCode Models (`https://opencode.ai/docs/models/`, 스키마 `https://opencode.ai/config.json`)

## 1. 사전 조건 및 모델 중복 다운로드 금지

- 베이스 모델 (`Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf`, `...-00002-of-00002.gguf`)은 사용자가 별도로 다운로드 중이다.
- 다운로드 완료 후 `configs/local.env.example`을 `configs/local.env`로 복사하고 `QWEN4_GGUF_DIR`을 슬래시(`/`) 경로로 채운다.
- **절대 금지**: `START-HERE.bat --family qwen4 --model UD-Q4_K_XL`만 단독 실행하면 36.2GB 모델을 다시 다운로드한다. 반드시 `--custom-gguf <기존 shard1 경로>`와 `--no-start`를 함께 사용한다.

## 2. PolyStrata 설치 (A0)

`third_party/PolyStrata` 저장소는 prebuilt CUDA 13 `strata-poly` 바이너리가 포함된 릴리즈 태그(`v0.2.20-poly.16`, `-ReleaseTag`로 변경 가능)로 clone한다 (`main` 최신 커밋은 릴리즈 아카이브와 소스 해시가 달라 로컬 컴파일로 폴백될 수 있음). 모델 다운로드와 `configs/local.env` 준비가 끝나면 헤더 검사(`--inspect`)와 prebuilt CUDA 13 `strata-poly` 설치를 실행한다.

```powershell
# 1) 모델 다운로드 전: 저장소 클론 및 third_party/*.gguf 부재 확인
.\serve\setup_polystrata.ps1 -CloneOnly

# 2) 모델 다운로드 + configs/local.env 작성 후: 헤더 검사만 먼저 확인
.\serve\setup_polystrata.ps1 -InspectOnly

# 3) prebuilt CUDA 13 strata-poly 설치 + 토크나이저 추출 + 초기 설정 생성 (모델 다운로드 없음, 서버 미기동)
.\serve\setup_polystrata.ps1
```

검증 기준 (A0):
- `START-HERE.bat --inspect <shard1>` 출력이 Qwen4 (`qwen4exp`)로 인식.
- `Get-ChildItem -Recurse -Filter *.gguf third_party` 결과가 비어 있음.

## 3. Qwen4-35B-A3B 4bit & RTX 5060 Laptop 8GB 최적화 설정

기본 설정은 `configs/serve.json`에 정의되어 있다. PolyStrata 공식 `docs/models/qwen4.md`의 **RTX 5060 Laptop 8GB VRAM / 32GB RAM (Windows, Blackwell `sm_120`, CUDA 13)** 실측 구성을 그대로 반영했다.

| 항목 | 설정값 | 근거 |
|---|---|---|
| 바인딩 | `127.0.0.1:8080` | `0.0.0.0` 금지 (AGENTS.md 규칙 6) |
| 문맥 길이 | `--max-context 8192` | banking77 입력이 1024 토큰 이내이며 8GB VRAM에서 KV 캐시 부담 최소화 |
| KV 캐시 양자화 | `--kv q8_0` | FP16 대비 KV 메모리 절감, 8GB 카드에서 전문가 캐시 공간 확보 |
| WDDM VRAM 여유 | `--vram-reserve-mib 640` | `setup.py`의 Windows 8GB 카드 WDDM 안전 하한 (`>=5.5 GiB` → `640 MiB`) |
| Cold 전문가 압축 | `--cold-q2-lut` | Cold 라우팅 전문가를 53.1% 압축 (`18.0 -> 8.46 GiB`), 32GB RAM 압박 완화 |
| 디코드 튜닝 | `--tail-skip 4 --defer-rank 4` | 공식 RTX 5060 Laptop 8GB 실측 (`60.3~68.2 tok/s`, peak VRAM `6,132 MiB`) |
| 32GB RAM 주의 | `--cold-lut`, `--lock-experts` **끄기** | 11.52 GiB PLE 샤드(shard 2)가 OS 페이지 캐시에 상주하도록 유지 |
| 선택 RAM 상한 | `-RamExpertsMib <MiB>` | 32GB RAM에서 스왑이 발생하면 `--ram-experts-mib`로 상한 지정 |

GPU 서버를 띄우기 전에는 브라우저/IDE 등 무거운 앱을 닫아 32GB RAM 여유를 확보한다.

## 4. 로컬 API 서버 실행 및 종료 (A1 / A4)

GPU 작업은 한 번에 하나만 실행한다. 시작 전에 `.locks/gpu.lock`을 잡고, 측정이 끝나면 서버를 내린 뒤 `nvidia-smi` 확인 후 락을 푼다.

```powershell
# 1) GPU 락 잡기
New-Item -ItemType Directory -Force .locks | Out-Null
New-Item -ItemType File .locks/gpu.lock -Value "antigravity A1 $(Get-Date -Format o)" -ErrorAction Stop

# 2) 베이스 모델(B0) 서버 기동 (127.0.0.1:8080)
.\serve\start_polystrata.ps1

# 2-alt) 학습 병합본(F1) 서버 기동 (I4 manifest 자동 검증 포함)
.\serve\start_polystrata.ps1 -RunDir artifacts/runs/<run_id>
# 병합본에 MTP 헤드가 없으면 -NoDraft 추가 (이 경우 B0도 -NoDraft로 재측정해 속도 조건 일치)
.\serve\start_polystrata.ps1 -RunDir artifacts/runs/<run_id> -NoDraft

# 3) 서버 종료 및 nvidia-smi 확인
.\serve\stop_server.ps1

# 4) GPU 락 해제
Remove-Item .locks/gpu.lock
```

### Thinking 비활성화 확인 결과 (소스 코드 기반)

`third_party/PolyStrata/terminal/serve/frontend.py` (L246, L897–912) 확인 결과, PolyStrata 서버는 아래 두 방식을 모두 지원해 Qwen4 템플릿의 `enable_thinking=False`로 매핑한다:
1. `chat_template_kwargs: {"enable_thinking": false}` (INTERFACE.md I5 기본값, vLLM/llama.cpp 호환)
2. `reasoning_effort: "off"` 또는 `"none"`

실제 모델 기동 후 A1 검증에서 응답 1건과 greedy 10건 x 2회 재현성(`bench/client.py --determinism-check 10`)을 실측 확인한다.

## 5. LoRA 및 병합 GGUF 호환성 검토

1. **PolyStrata (`strata-poly`) 런타임 LoRA**: **미지원** (소스 코드 확인).
   - `third_party/PolyStrata/engine/src/poly/` 전체 검색 결과, 일반 llama.cpp `--lora` 어댑터 로딩 플래그가 없다 (`qwen4_loop.hpp`의 loop 사이드카 검사는 레이어 LoRA 텐서가 포함되면 명시적으로 거부한다).
   - 따라서 PolyStrata에서 학습본을 서빙하려면 Codex(X4)가 같은 quant(`UD-Q4_K_XL`)로 GGUF→GGUF 병합한 파일(`merged_gguf`)을 `--custom-gguf`로 올려야 한다 (F1).
2. **병합 GGUF(`F1`) 호환성 체크리스트 (A4)**:
   - `bench/manifest.py`로 I4 소비자 검증 3항목 (스키마, `base_model` 신원, `dataset.eval_sha256`) 통과 확인.
   - `START-HERE.bat --inspect <merged_gguf>`로 `qwen4exp` 아키텍처, PLE 샤드 구조, embedded MTP (`blk.40`, `nextn_predict_layers=1`) 잔존 여부 확인.
   - MTP 헤드가 빠졌으면 `strata-poly`에 `--no-draft` (`-NoDraft`)가 필요하며, 공정한 속도 비교를 위해 베이스 `B0`도 `--no-draft`로 재측정한다.
3. **대체 경로 (`A5`: llama.cpp `--lora`)**:
   - `merged_gguf`가 `null`이거나, PolyStrata가 병합본을 로드하지 못하거나, 병합 재양자화로 LoRA가 소실된 신호(F1 정확도 == B0인데 학습 eval loss는 크게 감소)가 나오면 `serve/start_llamacpp.ps1`로 전환한다.
   - Qwen4 지원 (llama.cpp PR #33626 이후) Windows CUDA 12.8+/13 빌드를 `third_party/llama.cpp`에 배치하고, `127.0.0.1:8081`에서 베이스(`B0L`)와 `--lora <adapter_gguf>`(`F2L`)를 같은 엔진으로 비교한다.
   - 8GB VRAM에서는 `-NCpuMoe <N>` (`--n-cpu-moe`)로 MoE 전문가를 CPU로 오프로딩한다.

## 6. 평가 및 비교 실행 명령 (R14)

모든 GPU 작업은 `.locks/gpu.lock`을 잡고(`antigravity ...`) 실행하며, 측정이 끝나면 `serve/stop_server.ps1`로 서버를 내리고 `nvidia-smi` 확인 후 락을 푼다.

```powershell
$py = ".\.venv-bench\Scripts\python.exe"

# 1) B0: PolyStrata 베이스라인 평가 (127.0.0.1:8080 기동 후)
& $py -m bench.eval `
  --base-url http://127.0.0.1:8080/v1 `
  --eval data/processed/eval.jsonl `
  --labels data/processed/labels.json `
  --out results/B0-polystrata-base `
  --case B0 --engine polystrata --model base

# 2) B0L: llama.cpp 베이스라인 평가 (127.0.0.1:8081 기동 후)
# .\serve\start_llamacpp.ps1
& $py -m bench.eval `
  --base-url http://127.0.0.1:8081/v1 `
  --eval data/processed/eval.jsonl `
  --labels data/processed/labels.json `
  --out results/B0L-llamacpp-base `
  --case B0L --engine llamacpp --model base

# 3) F2L: llama.cpp + LoRA 어댑터 평가 (I4 manifest 검증 포함)
# .\serve\start_llamacpp.ps1 -RunDir artifacts/runs/<run_id>
& $py -m bench.eval `
  --base-url http://127.0.0.1:8081/v1 `
  --eval data/processed/eval.jsonl `
  --labels data/processed/labels.json `
  --out results/F2L-llamacpp-<run_id> `
  --case F2L --engine llamacpp --model <run_id>

# 4) 전후 비교 리포트 생성 (동일 엔진 + 동일 eval_sha256 쌍만 차이 계산)
& $py -m bench.compare --results-dir results --out results/COMPARE.md
```

> 참고: `results/` 아래에는 전체 eval (`n == 385`) 결과만 두며 폴더 이름은 `eval_id`와 같아야 한다. `--limit`이나 픽스처 실행은 `outputs/` 아래에 저장한다.

## 7. OpenCode 연동 방법

`https://opencode.ai/docs/models/` 및 `https://opencode.ai/config.json` (OpenCode V2 스키마) 기준으로 설정 템플릿을 `configs/serve.opencode.jsonc`에 정리했다.

- **핵심 스키마 (V2)**:
  - 최상위 키: `"providers"` (`"provider"` 단수형은 V1 deprecated)
  - OpenAI 호환 어댑터 패키지: `"package": "@opencode/ai/providers/openai-compatible"`
  - 엔드포인트: `"settings": { "baseURL": "http://127.0.0.1:8080/v1" }` (로컬 무인증이므로 `apiKey` 생략)
  - 모델 정의: `"models"` 아래에 `modelID` (서버 `GET /v1/models`가 반환하는 실제 ID), `capabilities`, `limit` (`context: 8192`) 명시
  - 사고 모드 제어: `"variants"`에 `no-think` (`body.chat_template_kwargs.enable_thinking: false`), `low`, `high` 정의
- **사용 절차**:
  1. `.\serve\start_polystrata.ps1`로 로컬 서버 기동 후 `curl.exe http://127.0.0.1:8080/v1/models`로 실제 `modelID` 확인.
  2. `configs/serve.opencode.jsonc`를 프로젝트 루트의 `opencode.jsonc`로 복사하고 `modelID`를 실제 값으로 맞춤.
  3. OpenCode 세션에서 `/models`로 `polystrata/qwen4-35b-a3b` (또는 `polystrata/qwen4-35b-a3b#no-think`) 선택, 또는 CLI 실행:
     ```powershell
     opencode run --model polystrata/qwen4-35b-a3b#no-think "Classify this message"
     ```
