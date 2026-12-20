# Antigravity Engineering Worklog (Inference & Benchmark)

> **목적**: Qwen4-35B-A3B 추론 서빙·벤치마크 파이프라인을 완성하면서 겪은 **설계 결정, 발생한 이슈, 원인 분석, 수정 이유, 실측 수치**를 시간순으로 기록한다. 프로젝트 완성 후 회고 및 기술 면접 준비의 1차 자료로 활용한다.
>
> **소유 경로**: `serve/**`, `bench/**`, `configs/serve.*`, `tests/bench/**`, `docs/status/antigravity.md` (다른 에이전트 파일 미수정)

---

## 타임라인 한눈에 보기

| 단계 | 날짜/시각 | 상태 | 핵심 요약 |
|---|---|---|---|
| Phase 1 | 2026-12-20 01:25 | 완료 | 공식 문서·소스 검토, 서빙/평가/비교 코드 및 테스트 구현 (모델 미실행 상태) |
| Phase 2 | 2026-12-20 03:35 | 완료 | 베이스 GGUF 실물 검증 → A0 설치 → A1 서버/thinking/greedy 검증 → A3 속도 실측 → GPU 반환 |
| Phase 3 | 2026-12-20 18:12 | 완료 (G2 요청) | 정식 385행 베이스라인 B0 평가 완료 (`accuracy 71.95%`, `valid_rate 98.70%`), `COMPARE.md` 초안 생성, GPU 반환 |
| Phase 4 | 대기 | 대기 (X4/G3) | Codex X4 (`manifest.json` + 병합/어댑터 GGUF) 완료 후 F1(또는 A5 llama.cpp) 평가 → A6 최종 `COMPARE.md` |

---

## Phase 1 — 공식 문서 분석 및 추론·벤치마크 파이프라인 구현 (2026-12-20 01:25)

### 1. 무엇을 왜 설계했는가 (설계 결정과 근거)

1. **엔진 선정 및 RTX 5060 Laptop 8GB / 32GB RAM 최적화 (`configs/serve.json`)**
   - **배경**: 35B MoE (`UD-Q4_K_XL`, 36.24 GB = shard1 24.72 GB + PLE shard2 11.52 GB)를 8GB VRAM + 32GB RAM 노트북에서 서빙해야 한다.
   - **결정**: PolyStrata `strata-poly` CUDA 13 엔진 + `--max-context 8192 --kv q8_0 --vram-reserve-mib 640 --cold-q2-lut --tail-skip 4 --defer-rank 4`.
   - **근거**:
     - `third_party/PolyStrata/docs/models/qwen4.md`의 동일 기종(RTX 5060 Laptop 8GB / 32GB RAM, Windows `sm_120`) 공식 실측 설정(`60.3–68.2 tok/s`, peak `6,132 MiB`)을 기준점으로 채택.
     - `--cold-q2-lut`: 자주 안 쓰이는 cold 라우팅 전문가를 2-bit LUT로 압축(53.1% 절감)해 32GB RAM 압박을 완화.
     - `--vram-reserve-mib 640`: `setup.py`의 Windows 8GB 카드 WDDM 디스플레이 안전 하한(`>=5.5 GiB` → `640 MiB`)을 적용해 Windows WDDM의 GPU→RAM 페이징 방지.
     - `--cold-lut`, `--lock-experts` **명시적 비활성화**: 32GB RAM 환경에서 11.52 GiB PLE 샤드(shard 2)가 OS 페이지 캐시에서 밀려나지 않도록 보호.
2. **LoRA vs 병합 GGUF 호환성 검토 (소스 코드 직접 확인)**
   - **확인**: `third_party/PolyStrata/engine/src/poly/` 전체 검색 결과, 일반 llama.cpp 스타일 런타임 `--lora` 로딩 미지원(`qwen4_loop.hpp`도 레이어 LoRA 텐서를 명시 거부).
   - **결정**: 학습본은 같은 quant(`UD-Q4_K_XL`)로 병합한 GGUF를 `--custom-gguf`로 서빙(F1). 병합 불가(`merged_gguf: null`) 또는 로드/품질 실패 시 `llama.cpp` (`PR #33626+`, `--lora`) 대체 경로(A5: `B0L`↔`F2L`)로 전환.
   - **공정 비교 원칙**: 병합본에 embedded MTP(`blk.40`)가 누락되면 `-NoDraft`로 띄우고 베이스 `B0`도 `-NoDraft`로 재측정해 속도 조건을 맞춘다. 엔진이 다른 쌍끼리는 정확도 차이를 계산하지 않는다.
3. **Thinking 비활성화 (소스 코드 확인)**
   - **확인**: `third_party/PolyStrata/terminal/serve/frontend.py` (L246, L897–912)에서 `chat_template_kwargs: {"enable_thinking": false}`와 `reasoning_effort: "off"` 모두 Qwen4 템플릿의 `enable_thinking=False`로 매핑됨을 확인.
   - **결정**: `docs/INTERFACE.md` I5에 따라 모든 평가 요청에 `temperature: 0`, `max_tokens: 32`, `stream: false`, `chat_template_kwargs: {"enable_thinking": false}`를 명시 전송.
4. **표준 라이브러리 기반 `.venv-bench` & 엔진 무관 평가 하네스**
   - **결정**: `bench/` (`client.py`, `speed.py`, `manifest.py`, `eval.py`, `compare.py`)를 Python 3.12 표준 라이브러리만으로 구현.
   - **근거**: 외부 의존성 충돌/오프라인 설치 리스크 제거, OpenAI 호환 `/v1/chat/completions`만 호출해 PolyStrata↔llama.cpp 전환 시 평가 코드 변경 0줄.
   - `eval.py`는 행 단위로 `predictions.jsonl`을 flush하고, 중단 후 재실행 시 완료된 `id`를 건너뛰어 중복 없이 이어서 실행하며, 다른 `eval_sha256` 혼합을 차단한다.
5. **OpenCode 연동 스키마 검증 (`configs/serve.opencode.jsonc`)**
   - **확인**: `https://opencode.ai/docs/models/` 및 공식 스키마 `https://opencode.ai/config.json` 직접 조회.
   - **핵심 차이**: 웹 검색 요약에는 구버전 V1(`"provider"` 단수 + `"npm": "@ai-sdk/openai-compatible"` + `"options"`)과 신버전 V2(`"providers"` 복수 + `"package": "@opencode/ai/providers/openai-compatible"` + `"settings"`)가 혼재해 있었음. 공식 JSON Schema에서 `"provider"`가 `deprecated: true`임을 확인하고 최신 V2 스키마로 작성.

### 2. Phase 1에서 발생한 이슈 및 해결

| # | 이슈 | 원인 | 해결 및 변경 이유 |
|---|---|---|---|
| 1 | `third_party/` 내 `.gguf` 다운로드 차단 가드가 오탐 발생 | 상류 `PolyStrata` git 저장소 자체가 483KB/2.7KB 테스트용 `.gguf` 픽스처 2개를 포함 | `serve/common.ps1`의 `Assert-NoGgufInThirdParty`가 `git -C third_party/PolyStrata ls-files '*.gguf'`에 tracked된 파일만 제외하고 신규/미추적 `.gguf`만 차단하도록 개선 |
| 2 | Windows 샌드박스 내 단위 테스트에서 `WinError 10013` (소켓 접근 거부) | 테스트가 실제 로컬 `ThreadingHTTPServer`(`127.0.0.1`)에 연결하려 했으나 AppContainer 샌드박스가 루프백 소켓도 차단 | `tests/bench/test_scoring.py`, `test_client_speed.py`를 `urllib.request.urlopen` 모킹(HTTP/SSE 페이로드·타이밍·예외 주입)으로 전환 → 네트워크 격리 환경에서도 0.2초 내 전수 검증 가능 |

---

## Phase 2 — 실모델 연동 · A0 설치 · A1 검증 · A3 속도 실측 (2026-12-20 03:35)

### 1. 발생한 이슈와 해결 과정 (실전 트러블슈팅)

| # | 이슈 | 원인 | 해결 및 교훈 |
|---|---|---|---|
| 3 | **`setup_polystrata.ps1` 실행 시 8~10GB VS 2022 Build Tools 자동 설치 시도** | `PolyStrata` `main` 브랜치에 최신 엔진 커밋이 추가되어 GitHub Releases의 prebuilt CUDA 13 아카이브 해시와 불일치(404) → `setup.py`가 로컬 컴파일 경로로 폴백해 `winget`으로 VS Build Tools 설치 시작 | 180초 타임아웃 알림으로 로그 확인 후 즉시 프로세스 종료. 로그가 안내한 최신 prebuilt 릴리즈 태그 **`v0.2.20-poly.16`**로 전환하고 `serve/setup_polystrata.ps1`에 `-ReleaseTag v0.2.20-poly.16` 고정 → **56초 만에 prebuilt CUDA 13 (`sm_120`) 설치 완료**. (교훈: 외부 툴 자동 설치는 반드시 릴리즈 태그를 고정하고 타임아웃 모니터링) |
| 4 | **`START-HERE.bat` 에러 시 비대화형 행(hang) 위험** | `START-HERE.bat`에 `if errorlevel 1 pause`가 있어 자동화 스크립트에서 실패 시 무한 대기 가능 | `serve/setup_polystrata.ps1`에서 `terminal/.venv`를 직접 생성하고 `terminal/setup.py`를 직접 호출하도록 변경 (`PYTHONUTF8=1` 유지) |
| 5 | **비-데몬 명령 종료 시 백그라운드 서버 프로세스가 함께 종료됨** | Windows Job Object가 `run_command` 종료 시 자식 프로세스 트리(`server.py` + `strata-poly.exe`)까지 정리 | 단일 세션 내에서 `try { start -> verify/eval/bench } finally { stop_server.ps1 }` 패턴으로 실행 → 오히려 오류 시에도 VRAM/프로세스 누수를 원천 차단하는 안전한 운영 패턴 확보 |
| 6 | **`/api/models/current`의 `model: null` 및 튜닝 설정 리로드 위험** | `start_polystrata.ps1`가 `.locks/polystrata-runtime.json`(PolyStrata `terminal/` 외부)으로 서버를 띄워, `polystrata.py benchmark`가 `/api/models/load` 호출 시 `current=false`로 판단해 튜닝 플래그가 빠진 `terminal/strata-*.json`으로 재로드할 위험 | 베이스 모델 기동 시 원본을 `.orig.bak`로 1회 백업하고 `terminal/strata-*.json`에 RTX 5060 8GB 튜닝 인자를 동기화해 기동 → `/api/models/current`에서 `current: true` 인식, 리로드 0회로 튜닝된 엔진 그대로 벤치마크 |
| 7 | **`bench/speed.py` 상대 경로 이중 결합 (`FileNotFoundError`)** | `subprocess.run(..., cwd=polystrata_dir)`에 상대 경로 `third_party/PolyStrata/polystrata.py`를 전달해 `third_party\PolyStrata\third_party\PolyStrata\polystrata.py`로 해석됨 | `run_polystrata_benchmark` 내부의 `polystrata_dir`, `poly_script`, `venv_py`, `out_path`를 모두 `.resolve()` 절대 경로로 통일 |
| 8 | **Python 3.12 `threading.Thread` 내부 메서드 충돌 (`TypeError: 'Event' object is not callable`)** | `NvidiaSmiSampler(threading.Thread)`에서 `self._stop = threading.Event()`를 선언해 Python 3.12 `Thread.join()`이 내부 호출하는 `self._stop()` 메서드를 덮어씀 | `self._stop` → `self._stop_event`로 변경하고 `test_nvidia_smi_sampler_thread_join` 회귀 단위 테스트 추가 (12/12 PASS) |

### 2. 실측 결과 (RTX 5060 Laptop 8GB / 32GB RAM, Windows 11, CUDA 13)

- **모델 로드**:
  - 첫 로드 `75.7 s` (cold T-MAC LUT `.tmaclut` `9.61 GiB` 캐시 생성 `65.89 s` 포함)
  - 캐시 생성 후 재기동 `~15 s`
  - 적재 VRAM: `6,412 MiB / 8,151 MiB` (라우팅 전문가 `1,754 / 10,496` VRAM 상주, 15 CPU 스레드, MTP window 8 활성)
- **A1 기능 검증**:
  - `GET /v1/models` 실측 `modelID`: **`qwen4-35b-a3b-ud-q4_k_xl`** (`configs/serve.opencode.jsonc` 반영 완료)
  - Thinking 비활성화(`chat_template_kwargs: {"enable_thinking": false}`): 단건 응답 `content="lost_or_stolen_card"`, `reasoning_content=null`, `completion_tokens=6`, `latency_ms=3826.4` → thinking 누출 없음 확인
  - Greedy 재현성(10건 × 2회, `temperature=0`, `max_tokens=32`): **10/10 완전 일치** (`mismatches: []`)
- **A2 픽스처 평가** (`results/smoke-polystrata-base/metrics.json`, 3행):
  - `accuracy = 1.0000` (3/3), `valid_rate = 1.0000`, `p50 = 1748.4 ms`, `p95 = 1844.6 ms`
- **A3 속도 벤치마크**:
  - **PolyStrata 네이티브** (`results/B0-polystrata-base/speed.json`, 2회 실행 중 2회차):
    - `short` (33 in / 256 out): TTFT `0.928 s`, prefill `36.2 tok/s`, **decode `37.4 tok/s`**, cache hit `82.6%`, MTP 적중 `78.7%`, peak VRAM `7.02 GiB`, peak RAM `28.06 GiB`
    - `long-2000` (2,959 in / 256 out): TTFT `14.508 s`, prefill `204.7 tok/s`, **decode `29.0 tok/s`**, cache hit `81.5%`, MTP 적중 `59.7%`, peak VRAM `7.01 GiB`, peak RAM `28.32 GiB`
  - **API 스트리밍** (`results/B0-polystrata-base/speed_api.json`, `max_tokens=128`, thinking off):
    - `ttft_ms_p50 = 106.0 ms` (`short#1 87.1 ms`, `short#2 109.9 ms`, `medium#2 102.1 ms`)
    - `decode_tok_s_mean = 41.74 tok/s` (warm `medium#2`: **`58.59 tok/s`**, peak VRAM `6.24 GiB`; 전체 peak VRAM `6.78 GiB`)
  - **성능 편차 원인 분석**: 측정 시점 호스트 가용 물리 RAM이 `0.49 GiB`로 빠듯해 `strata-poly`가 `1024 MiB` hot budget만 RAM에 고정하고 나머지 cold 전문가를 파일 캐시에서 읽음. 데스크톱 앱 정리로 RAM 여유 확보 시 공식 실측(`60.3–68.2 tok/s`) 수준에 더 근접할 것으로 판단.
- **자원 정리 확인**:
  - `serve/stop_server.ps1` 실행 후 `nvidia-smi` **`0 MiB / 8,151 MiB (0%)`** 확인 및 `.locks/gpu.lock` 해제 완료 (Codex 학습 대기).

---

## Phase 3 — A3 정식 385행 베이스라인 평가 완료 및 G2 리뷰 요청 (2026-12-20 18:12)

### 1. 실행 결과 (`results/B0-polystrata-base/`)
- **입력 데이터**: `data/processed/eval.jsonl` (`385`행, 77라벨 × 5샘플, `eval_sha256 = 68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9` — Codex X1 해시와 일치).
- **소요 시간**: `681.3 s` (약 11분 21초, 행당 평균 `1.77 s`).
- **핵심 지표**:
  - **`accuracy`**: **`71.95%`** (`0.719481`, 277/385)
  - **`valid_rate`**: **`98.70%`** (`0.987013`, 380/385 — 77개 라벨 포맷 준수 및 thinking 누출 없음 확인)
  - **`latency_ms_p50`**: `1,675.1 ms` / **`latency_ms_p95`**: `2,307.5 ms`
- **주요 오답 패턴 (상위 5건)**:
  - `pending_card_payment` → `pending_transfer` (유사 도메인 의도 혼동)
  - `unable_to_verify_identity` → `lost_or_stolen_phone`
  - `order_physical_card` → `card_payment_fee_charged`
  - `contactless_not_working` → `card_linking`
  - `declined_cash_withdrawal` → `atm_support`
  - → 77개 세분화 의도 중 유사 라벨 간 경계에서 주로 오답이 발생하며, 약 **28%p 개선 여지**가 있어 LoRA 학습 전후 비교 실험에 이상적인 베이스라인임.
- **자원 정리**: `serve/stop_server.ps1` 종료 후 `nvidia-smi` **`0 MiB / 8,151 MiB (0%)`** 및 `.locks/gpu.lock` 해제 확인.
- **비교 리포트 초안**: `bench/compare.py`로 `results/COMPARE.md` 생성 확인. `docs/status/antigravity.md`에 `READY FOR REVIEW: G2` 기록 완료.

---

## 면접·회고용 핵심 포인트 (누적 정리)

1. **제한된 자원(8GB VRAM / 32GB RAM)에서 35B MoE를 돌린 방법**
   - 36.2GB 모델을 GPU에 다 못 올리므로, dense 가중치 + KV 캐시(`q8_0`) + 상위 활성 전문가(`1,754/10,496`)만 VRAM에 올리고(`6.4 GiB`, WDDM 예약 `640 MiB` 확보), cold 전문가는 2-bit T-MAC LUT(`--cold-q2-lut`, `9.61 GiB`)로 압축해 CPU/파일 캐시와 비동기 중첩(`--tail-skip 4 --defer-rank 4`) 처리. 그 결과 8GB 노트북 GPU에서 warm decode 최대 `58.59 tok/s`, TTFT `102 ms` 달성.
2. **문서만 믿지 않고 소스·스키마를 직접 검증해 사고를 예방한 사례**
   - OpenCode V1/V2 스키마 혼재를 `opencode.ai/config.json` 직접 조회로 해소.
   - PolyStrata의 `enable_thinking: false` 처리 위치(`frontend.py`)와 런타임 LoRA 미지원(`engine/src/poly/`)을 소스 코드로 직접 확정.
   - `main` 브랜치 prebuilt 404 → VS BuildTools 자동 설치 폴백을 180초 타임아웃 모니터링으로 차단하고 릴리즈 태그(`v0.2.20-poly.16`)를 고정해 56초 설치로 전환.
3. **재현 가능하고 공정한 벤치마크 설계**
   - `eval.py`는 엔진 비의존 OpenAI API + 엄격한 exact-match 채점 + 중단 재개 중복 방지 + `eval_sha256` 무결성 검증.
   - `manifest.py`는 학습↔추론 간 계약(스키마 + 모델 신원/바이트 크기 + `eval_sha256`)을 경계에서 검증해 잘못된 아티팩트 서빙을 원천 차단.
   - `compare.py`는 동일 엔진·동일 `eval_sha256` 쌍에서만 전후 차이 및 예측 뒤바뀜(`W→R`/`R→W`)을 계산해 공정성 유지.
4. **멀티 에이전트 병렬 개발에서의 자원·경계 관리**
   - 파일 소유권 분리(학습 `train/` vs 서빙·평가 `serve/`, `bench/`), 파일 계약(`manifest.json`) 기반 느슨한 결합, 단일 공유 자원(GPU)만 `.locks/gpu.lock`으로 직렬화하고 종료 후 `nvidia-smi`로 0 MiB 반환까지 검증.
