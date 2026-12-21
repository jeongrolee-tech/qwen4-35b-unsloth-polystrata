# Antigravity status

최신 항목을 맨 위에. 형식은 AGENTS.md "진행 보고".
상세 회고·이슈 추적 워크로그: `serve/WORKLOG.md`.

## 2026-12-21 10:59 R24 REPEAT REPRODUCIBILITY CHECK DONE
- 한 일:
  - **(0)** R24 1차 실행 서버 로그(`.locks/polystrata-server.{out,err}.log`)를 `outputs/r24/`로 보존.
  - **(1)~(4)** 시작 시 가용 RAM **`20.39 GiB / 31.43 GiB`** (≥ 19 GiB) 확인 → `.locks/gpu.lock` (`antigravity R24-repeat`) 획득 → `start_polystrata.ps1`(동일 B0 인자) 기동 → `outputs/r24-repeat/B0-polystrata-base/`에 385행 재평가(`3m 32s`, `results/` 미변경) → 서버 종료(PID 34252) → 이번 로그를 `outputs/r24-repeat/`에 복사 → 락 해제.
- 검증:
  - **반복 실행 결과 (`outputs/r24-repeat/B0-polystrata-base/`)**:
    - `n = 385`, **`accuracy = 72.99%` (281/385)**, **`valid_rate = 99.48%` (383/385)**, 지연 `p50 = 505.5 ms / p95 = 592.7 ms`.
  - **예측 비교 (`results/B0-polystrata-base/` 283/385 vs `outputs/r24-repeat/` 281/385)**:
    - 바뀐 답 개수: **19 / 385건** (`6 W→R`, `8 R→W`, 순변화 `-2` / `-0.52 pp`, valid `+1`).
    - (참고: busy `0.49 GiB` 277/385 대비 R24 #1은 `31건`, R24 repeat은 `28건` 차이.)
  - **두 서버 로그의 전문가 배치 비교 (`third_party/PolyStrata/terminal/strata-qwen4-qwen4-35b-a3b-ud-q4_k_xl.log`)**: **동일하지 않았음**.
    - R24 #1 (`10:39`, 가용 RAM `19.52 GiB`): VRAM 전문가 **`1,700 / 10,496` (`3.3 GiB`)**, cold Q2 LUT 활성 **`8,796`**, RAM hot budget **`7,973 MiB`** (`15.3 GiB` free for 17.1 GiB), PCIe H2D probe `3.6 GB/s → expert swaps 8`.
    - R24 repeat (`10:54`, 가용 RAM `20.39 GiB`): VRAM 전문가 **`1,730 / 10,496` (`3.4 GiB`)**, cold Q2 LUT 활성 **`8,766`**, RAM hot budget **`8,697 MiB`** (`16.0 GiB` free for 17.1 GiB), PCIe H2D probe `28.2 GB/s → expert swaps 36`.
  - **결론**: PolyStrata는 기동 시점의 가용 VRAM/RAM과 PCIe 프로브에 따라 VRAM 전문가 수(`+30`), `--cold-q2-lut` 대상 전문가 수(`-30`), RAM hot budget(`+724 MiB`)을 동적으로 배정한다. `--cold-q2-lut`(2-bit 손실)와 `--tail-skip 4`/`--defer-rank 4`(VRAM 밖 전문가 대상)가 걸려 있어, 같은 서버 세션 내에서는 결정적(A1 10/10 일치)이지만 **서버 재기동 간에는 기동 시 미세한 VRAM/RAM 차이만으로도 전문가 경계가 바뀌어 19건 내외의 경계선 greedy 예측이 달라진다** (약 73.0–73.5% 대역). 반면 `llama.cpp`는 가용 RAM과 무관하게 고정 정밀도(`UD-Q4_K_XL`)를 써 재기동 간 **0/385건** 차이를 보였다.
  - **상태 확인**: `results/` 변경 0건, `.locks/gpu.lock=False`, `.locks/server.pid=False`.
- 다음 / 막힌 점:
  - `docs/status/antigravity.md` 로컬 커밋 (push 미실행).

## 2026-12-21 10:45 R24 DONE (IDLE-HOST FAIR BENCHMARK)
- 한 일:
  - Claude `GO` 승인 후 `.\serve\run_r24_bench.ps1` 실행 (시작 시 가용 RAM **`19.52 GiB / 31.43 GiB`** >= 19 GiB 게이트 통과, 총 소요 `5m 8s`).
  - **(a)~(d) PolyStrata B0 재측정**: 기존 B0와 동일한 서버 인자로 기동 → 385행 재평가(`results/B0-polystrata-base/`) → 네이티브 `speed.json`(2회차) 및 API `speed_api.json`(`max_tokens=128, warmup=1, repeats=2`) 측정 → 서버 종료.
  - **(e)~(g) llama.cpp B0L API 속도 측정**: LoRA 없이 베이스 기동 → 동일 API 설정으로 `results/B0L-llamacpp-base/speed_api.json` 측정 → 서버 종료, `nvidia-smi` 확인 및 `.locks/gpu.lock` 해제.
  - **(h) 정리**: `bench/speed.py`에서 `speed_api.json`의 `model` 필드 경로 치환(R07) 적용 후 `results/COMPARE.md` 재생성 (4절에 동일 조건 API 속도 + 385행 지연 비교 표 추가, 채점 방식 미변경, 엔진 간 정확도 차이 미계산).
- 검증:
  - **PolyStrata B0 385행 (`results/B0-polystrata-base/`)**:
    - `n = 385` (중복 id `0`), `eval_sha256 = 68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9` 일치, `<think>` **0건**.
    - **`accuracy = 0.735065` (73.51%, 283/385)**, **`valid_rate = 0.992208` (99.22%, 382/385)**.
    - **385행 지연**: `p50 = 515.8 ms`, `p95 = 609.3 ms` (기존 앱 열림 상태 `1675.1 / 2307.5 ms` 대비 대폭 개선).
    - **지난 B0(`277/385`, 가용 RAM `0.49 GiB`) 대비 예측 차이**: 총 **31건 변경** (`12 W→R`, `6 R→W`, **순증 `+6`** / `+1.56 pp`, `valid` `+2`).
      - **원인 (R09 가설 실증)**: PolyStrata는 `STRATA_RAM_KEEP_GIB=7 GiB`를 남기고 가용 RAM에 따라 hot 전문가 예산을 동적으로 잡는다. 앱이 열린 상태(`0.49 GiB`)에서는 최소 hot 예산(`1024 MiB`)으로 축소되어 대부분 전문가가 손실 2-bit `--cold-q2-lut` 경로를 탔으나, 앱을 닫은 상태(`19.52 GiB`)에서는 훨씬 많은 전문가가 원본 `UD-Q4_K_XL` 정밀도로 RAM에 유지되면서 경계선 greedy 예측 31건이 바뀌고 정확도·유효율이 함께 상승했다. (반면 llama.cpp는 RAM과 무관하게 전 전문가 `UD-Q4_K_XL` 그대로 계산하므로 앱 열림↔닫힘 재측정에서 0/385건 차이.)
  - **PolyStrata 네이티브 속도 (`results/B0-polystrata-base/speed.json`, 2회차, 19.52 GiB)**:
    - `short` (33 in / 256 out): `TTFT 0.29 s`, `prefill 120.3 tok/s`, **`decode 78.2 tok/s`**, cache hit `84.2%`, MTP `71.6%`, peak VRAM `6.84 GiB`, peak RAM `22.34 GiB` (기존 37.4 tok/s → 2.1배).
    - `long-2000` (2,959 in / 256 out): `TTFT 11.90 s`, `prefill 250.0 tok/s`, **`decode 78.0 tok/s`**, cache hit `81.5%`, MTP `78.9%`, peak VRAM `7.37 GiB`, peak RAM `23.51 GiB` (기존 29.0 tok/s → 2.7배).
  - **동일 조건 API 속도 및 385행 지연 비교 (`results/COMPARE.md` 4절, `max_tokens=128, warmup=1, repeats=2`)**:
    - **PolyStrata (`B0`)**: 385행 `p50 515.8 ms / p95 609.3 ms`, API `TTFT p50 113.8 ms / p95 541.3 ms`, **`decode mean 80.74 tok/s`** (warm `medium#2` `88.57 tok/s`), peak VRAM `7.09 GiB`.
    - **llama.cpp (`B0L`)**: 385행 `p50 357.9 ms / p95 870.2 ms`, API `TTFT p50 107.7 ms / p95 5780.9 ms`, **`decode mean 34.77 tok/s`**, peak VRAM `3.51 GiB`.
  - **종료 및 락 상태**: `.locks/gpu.lock=False`, `.locks/server.pid=False`, 서버 프로세스(`29356`, `43192`) 모두 종료 확인.
- 다음 / 막힌 점:
  - Antigravity 소유 경로 로컬 커밋 진행 예정 (push 미실행).

## 2026-12-21 10:20 R24 PREP DONE · READY FOR GO (CPU)
- 한 일:
  - **(1) 기존 B0 보존**: `results/B0-polystrata-base/` (4개 파일: `metrics.json`, `predictions.jsonl`, `speed.json`, `speed_api.json`)를 `outputs/B0-polystrata-base-busy-20261220/`로 복사 보존 (원본 유지).
  - **(2) R24 실행 스크립트 작성 (`serve/run_r24_bench.ps1`)**:
    - 시작 시 가용 RAM 기록 및 `>= 19.0 GiB` 게이트 (미만이면 GPU/결과를 건드리지 않고 즉시 중단).
    - GPU 락 획득 → (a) `start_polystrata.ps1` (기존 B0 인자 동일) → (b) B0 385행 재평가(`results/B0-polystrata-base/`) → (c) `bench.speed --mode polystrata` (`max_tokens=256, prompt_tokens=2000,8000`) 및 `--mode api` (`max_tokens=128, warmup=1, repeats=2`) → (d) 서버 종료 → (e) `start_llamacpp.ps1` (LoRA 없음) → (f) `bench.speed --mode api` 동일 설정 → `results/B0L-llamacpp-base/speed_api.json` → (g) 서버 종료 및 `nvidia-smi` 확인 + `finally` 락 해제 → (h) `bench.compare` 재생성.
  - **(3) `bench/compare.py` 최소 수정**: `speed_api.json`을 읽어 4절(`API Speed & 385-Row Latency`)에 두 엔진의 385행 지연 p50/p95와 API TTFT p50/p95, decode tok/s, peak VRAM을 같은 조건 표로 출력하도록 추가 (채점 방식 미변경, 엔진 간 정확도 차이 미계산).
- 검증 (GPU 미사용):
  - `outputs/B0-polystrata-base-busy-20261220/` 4개 파일 복사 확인, `git status -s -- results/` 변경 0건.
  - PowerShell 5.1 AST 파싱 (`serve/run_r24_bench.ps1`): **0 errors**.
  - `.\serve\run_r24_bench.ps1 -DryRun`: `DRYRUN_EXIT=0`, `gpu.lock=False`, 현재 가용 RAM `10.84 GiB / 31.43 GiB`에서 `[RAM-GATE]` 차단 동작 및 `(a)~(h)` 순서 확인.
  - `.venv-bench\Scripts\python.exe -m unittest discover -s tests/bench -v`: **16/16 PASS (0.276s)**.
- 다음 / 막힌 점:
  - **READY FOR GO** (Claude의 `GO` 신호 및 가용 RAM `>= 19 GiB` 확보 후 `.\serve\run_r24_bench.ps1` 실행 대기).

## 2026-12-21 03:08 R23 DONE (LOCAL COMMIT)
- 한 일: G4 통과 후 Antigravity 소유 경로(`serve/`, `bench/`, `configs/serve.json`, `configs/serve.opencode.jsonc`, `tests/bench/`, `results/`, `docs/status/antigravity.md`)를 경로별 `git add`로 스테이징하고 로컬 커밋 완료 (push 미실행).
- 검증:
  - 커밋 해시: **`1670cce`** (`[antigravity] Add serving, benchmark harness, night eval runner, and B0/B0L/F2L results`)
  - 커밋 파일 수: **31개** (`5585 insertions(+)`, 최대 파일 `57,439` bytes)
  - 커밋 전 검사: 금지 파일(`gguf`, `safetensors`, `third_party`, `outputs`, `artifacts`, `configs/local.env`) **0건**, 사용자 폴더 절대 경로(`Users[\\/]`) **0건**, 비밀값 패턴 **0건**.
- 다음 / 막힌 점: 없음 (Antigravity 범위 완료).

## 2026-12-21 03:06 G4 B0L IDLE RE-MEASURE & COMPARE DONE
- 한 일:
  - 기존 작업 중 측정 B0L(`results/B0L-llamacpp-base/`, 12-20 21:00, 가용 RAM `2.52 GiB`)을 삭제하지 않고 `outputs/B0L-llamacpp-base-busy-20261220/`로 이동해 기록 보존.
  - F2L(12-21 새벽, 앱 닫은 상태, 가용 RAM `19.4 GiB`)과 동일한 조건에서 `.\serve\run_night_eval.ps1` 실행 (시작 가용 RAM `20.51 GiB / 31.43 GiB`) → B0L 385행 재측정(`3m 6s` 소요), F2L(`20261221-0034-night-09842198`)은 이미 385행 완료로 자동 건너뜀.
  - `bench/compare.py` 2절 아래에 `B0L`/`F2L` 동일 조건 측정 주석 추가 후 `results/COMPARE.md` 재생성 (채점 방식·마크다운 처리 미변경).
  - 측정 종료 후 `llama-server` (PID 53400) 종료 및 `.locks/gpu.lock` 해제 확인.
- 검증:
  - **B0L 재측정 (`results/B0L-llamacpp-base/`)**:
    - `n = 385` (중복 id 0건), `eval_sha256 = 68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9` (이전 B0L·F2L과 일치), `<think>` **0건**.
    - **`accuracy = 0.688312` (68.83%, 265/385)**, **`valid_rate = 0.924675` (92.47%, 356/385)**.
    - **이전 B0L(265/385) 대비 greedy 예측 일치**: 달라진 id **0건** (`diff_pred_ids = 0`, `diff_correct_ids = 0`, 385/385 완전 일치).
    - **지연 변화 (앱 열림 2.52 GiB → 앱 닫힘 20.51 GiB)**: `p50` `814.9 ms → 357.9 ms`, `p95` `4050.7 ms → 870.2 ms` (F2L `369.1 ms / 849.1 ms`와 동등).
  - **COMPARE.md 2절 (`B0L → F2L`)**: 정확도 `68.83% → 77.66%` (`+8.83 pp`), `valid_rate` `92.47% → 100.00%` (`+7.53 pp`), Flips `41 W→R / 7 R→W / +34 Net`.
  - **종료 및 락 상태**: `.locks/gpu.lock=False`, `.locks/server.pid=False`, `nvidia-smi` `0 MiB / 8,151 MiB`.
- 다음 / 막힌 점:
  - **READY FOR REVIEW: G4** (Claude 최종 리뷰 대기).

## 2026-12-21 02:57 UTF-8 ENCODING FIX DONE (CPU)
- 한 일: `serve/common.ps1` 상단에 `$OutputEncoding`, `[Console]::OutputEncoding`, `[Console]::InputEncoding`을 UTF-8(BOM 없음)로 설정하고 `$env:PYTHONUTF8 = "1"`, `$env:PYTHONIOENCODING = "utf-8"`을 지정해 PowerShell 5.1이 Python UTF-8 stdout(`adapter_gguf_path` 한글 경로 포함)을 CP949로 오해석하지 않도록 수정.
- 검증 (GPU 미사용):
  - **(a)** `.\serve\start_llamacpp.ps1 -RunDir artifacts/runs/20261221-0034-night-09842198 -DryRun`: 예외 없이 통과. 출력 `--lora` 경로가 `<REPO_ROOT>/artifacts/runs/20261221-0034-night-09842198/adapter_gguf/adapter-q8_0.gguf`로 한글(`개인프로젝트2`) 유지 및 `Test-Path(--lora)=True` 확인.
  - **(b)** `.\serve\run_night_eval.ps1 -DryRun`: `[F2L] Found latest run with manifest.json: artifacts/runs/20261221-0034-night-09842198` → `[DryRun] Manifest verified for run_id=20261221-0034-night-09842198` 통과, `DRYRUN_EXIT=0`, `gpu.lock=False` (`avail=19.44 GiB / total=31.43 GiB`).
- 다음 / 막힌 점: Claude의 실제 F2L (`serve/run_night_eval.ps1`) 실행 대기.

## 2026-12-21 02:51 LLAMACPP-SRC DONE (CPU)
- 한 일: `third_party/llama.cpp-src`에 `ggml-org/llama.cpp` 태그 `b13536` 소스를 shallow fetch + checkout 완료 (빌드 미실행, GPU 미사용).
- 검증: `git -C third_party/llama.cpp-src rev-parse HEAD` = `165d8a2fefaffe02335ca2c98a225c6b1158b04a` (`165d8a2fe`, `third_party/llama.cpp` 서버 바이너리 `build 13536`과 일치). `src/`, `ggml/`, `common/`, `gguf-py/`, `convert_lora_to_gguf.py`, `convert_hf_to_gguf.py` 모두 존재 확인.
- 다음 / 막힌 점: Codex LoRA → GGUF 변환 및 `run_night_eval.ps1` F2L 실행 대기.

## 2026-12-21 00:28 READY: night-run
- 한 일:
  - **P0-4 (R15) 재확인**: `.locks/gpu.lock=False`, `.locks/server.pid=False`, `llama-server`/`strata-poly` 미실행, `results/B0L-llamacpp-base/` 385행 완료 상태 확인.
  - **`serve/run_night_eval.ps1` 작성**: `docs/handoff/night-run.md` 명세 구현.
    - 시작 시 가용/전체 RAM 기록 (`Get-CimInstance` + `GlobalMemoryStatusEx` 폴백).
    - `.locks/gpu.lock`이 이미 있으면 기다리지 않고 즉시 종료(남의 락 미삭제); 비어 있으면 `antigravity night <ISO8601>` 원자적 획득.
    - **B0L**: `results/B0L-llamacpp-base/`에 `n=385` 및 현재 `eval.jsonl`과 일치하는 `eval_sha256`이 이미 있으면 건너뜀; 없으면 `start_llamacpp.ps1` → `bench.eval` → `stop_server.ps1`.
    - **F2L**: `artifacts/runs/` 아래 `manifest.json`이 있는 최신 run을 `bench/manifest.py --json`으로 검증하고 통과 시에만 `start_llamacpp.ps1 -RunDir` → `bench.eval` (`results/F2L-llamacpp-<run_id>/`) → `stop_server.ps1`.
    - **Compare**: `bench.compare`로 `results/COMPARE.md` 재생성.
    - `finally`에서 예외/실패 여부와 무관하게 서버 종료 및 본인 락 해제, `outputs/night/eval.log`와 `outputs/night/eval_summary.json` 저장.
- 검증:
  - PowerShell 5.1 AST 파싱 검사 (`serve/run_night_eval.ps1`): **0 parse errors**.
  - `.\serve\run_night_eval.ps1 -DryRun` 실행 (`EXIT=0`, `gpu.lock=False`):
    ```text
    [2026-12-21T00:27:15+09:00] === run_night_eval.ps1 start (DryRun=True, SimulateFailureStep='') ===
    [2026-12-21T00:27:15+09:00] Host RAM at start: avail=3.14 GiB / total=31.43 GiB
    [2026-12-21T00:27:15+09:00] [lock] Acquired .locks/gpu.lock ('antigravity night-dryrun 2026-12-21T00:27:15.7810621+09:00')
    [2026-12-21T00:27:15+09:00] Eval dataset sha256: 68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9
    [2026-12-21T00:27:15+09:00] [B0L] SKIP: results/B0L-llamacpp-base already has n=385 with matching eval_sha256
    [2026-12-21T00:27:15+09:00] [F2L] SKIP: no completed run with manifest.json under artifacts/runs
    [2026-12-21T00:27:15+09:00] [DryRun] Would run: .venv-bench/Scripts/python.exe -m bench.compare
    [2026-12-21T00:27:15+09:00] [DryRun] Would invoke serve/stop_server.ps1 to stop llama-server and verify nvidia-smi.
    [2026-12-21T00:27:15+09:00] [lock] Released .locks/gpu.lock
    [2026-12-21T00:27:15+09:00] Wrote summary -> outputs/night/eval_summary.json (overall_status=dry_run_ok, lock_released=True)
    [2026-12-21T00:27:15+09:00] === run_night_eval.ps1 end (exit=0) ===
    ```
  - 실패 시 정리 확인 (`.\serve\run_night_eval.ps1 -DryRun -SimulateFailureStep f2l`, `EXIT=1`, `gpu.lock=False`):
    ```text
    [2026-12-21T00:27:15+09:00] [ERROR] Simulated failure in step f2l (DryRun).
    [2026-12-21T00:27:15+09:00] [DryRun] Would invoke serve/stop_server.ps1 to stop llama-server and verify nvidia-smi.
    [2026-12-21T00:27:15+09:00] [lock] Released .locks/gpu.lock
    [2026-12-21T00:27:15+09:00] Wrote summary -> outputs/night/eval_summary.json (overall_status=failed, lock_released=True)
    [2026-12-21T00:27:15+09:00] === run_night_eval.ps1 end (exit=1) ===
    ```
  - `outputs/night/eval_summary.json` 생성 확인 (`lock_acquired=true`, `lock_released=true`, `server_stopped_in_finally=true`).
  - **Claude 리뷰 수정 (PowerShell 5.1 `2>&1` stderr 예외 방지, 00:32)**:
    - `serve/common.ps1`에 `Invoke-NativeCommand` 헬퍼 추가 (헬퍼 내부에서만 `$ErrorActionPreference = "Continue"`, `ErrorRecord`(stderr)와 stdout 분리 수집, 둘 다 문자열로 `eval.log`에 기록, 성공 여부는 `$LASTEXITCODE`로만 판정, `finally`에서 `ErrorActionPreference` 복원).
    - `serve/run_night_eval.ps1`의 네이티브 Python 호출 4곳(`bench.eval` B0L, `bench/manifest.py --json`, `bench.eval` F2L, `bench.compare`)을 모두 `Invoke-NativeCommand`로 교체. `manifest.py --json`은 `$manifestRes.stdout | ConvertFrom-Json`으로 stdout만 파싱.
    - 헬퍼 검증 (`.venv-bench/Scripts/python.exe` 3.12, `$ErrorActionPreference='Stop'` 상태):
      - **(a) stdout JSON + stderr 경고 + exit 0**: `exit_code=0 json.ok=True stdout_lines=2 stderr=warning: sample stderr line EAP_after=Stop` (예외 없이 성공, stderr 미혼입, stderr 후 출력 `after_stderr` 보존).
      - **(b) stdout + stderr + exit 3**: `exit_code=3 treated_as_failure=True stdout=before_fail stderr=error: boom EAP_after=Stop`.
    - 수정 후 `.\serve\run_night_eval.ps1 -DryRun` 재실행: `DRYRUN_EXIT=0`, `gpu.lock=False`, `avail=19.02 GiB / total=31.43 GiB`, `overall_status=dry_run_ok`, `lock_released=True`.
- 다음 / 막힌 점:
  - **READY: night-run** (Codex `train/run_night.ps1` `READY: night-run` 확인 후 야간 실행 개시 가능).

## 2026-12-20 21:02 R15 DONE · R03(B0L) DONE
- 한 일:
  - 시작 직전 가용 RAM `2.52 GiB / 31.43 GiB` 기록 후 `.locks/gpu.lock` (`antigravity A5-B0L`) 획득.
  - `serve/start_llamacpp.ps1`로 `llama-server` (`127.0.0.1:8081`, PID 46756) 기동 → **B0L 정식 385행 베이스라인 평가(`results/B0L-llamacpp-base/`)** 완료 (`8m 43s` 소요).
  - `bench/compare.py`로 `results/COMPARE.md` 재생성 (`B0-polystrata-base`, `B0L-llamacpp-base` 2행, 교차 엔진 차이 미계산).
  - 평가 종료 후 `serve/stop_server.ps1`로 `llama-server` (PID 46756) 종료 → `nvidia-smi` **`0 MiB / 8,151 MiB (0%, No running processes found)`** 확인 → `.locks/gpu.lock` 및 `.locks/server.pid` 해제 완료.
- 검증:
  - **실제 서버 실행 인자**: `-m <QWEN4_GGUF_DIR>/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf --host 127.0.0.1 --port 8081 -c 8192 --jinja -fa on --cache-type-k q8_0 --cache-type-v q8_0 --n-cpu-moe 40` (`--n-cpu-moe 40` 이유: 8GB VRAM 환경에서 35B MoE 전문가 레이어를 CPU/RAM으로 오프로드해 VRAM OOM 방지).
  - **서버 로그 인식 요약** (`.locks/llamacpp-server.err.log`): `blk.40.*` (MTP/nextn 미사용 텐서) 정상 무시, `n_ctx_slot = 8192`, `model loaded`, `listening on http://localhost:8081`.
  - **Thinking 비활성화**: `--jinja` + `chat_template_kwargs: {"enable_thinking": false}` 적용. 385행 `predictions.jsonl` 중 `<think>` / `</think>` **0건**.
  - **B0L 정식 385행 결과** (`results/B0L-llamacpp-base/metrics.json`, `predictions.jsonl` 385행, 작업 중 측정 (하한)):
    - `n = 385` (중복 id 0건)
    - `eval_sha256 = 68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9` (B0와 일치)
    - **`accuracy = 0.688312` (68.83%, 265/385)**
    - **`valid_rate = 0.924675` (92.47%, 356/385)**
    - `latency_ms_p50 = 814.862 ms`, `latency_ms_p95 = 4050.71 ms`
  - **오답/무효 예시 5개** (`label` → `prediction`):
    1. `eval-00005`: `card_payment_fee_charged` → `**card_payment_fee_charged**`
    2. `eval-00006`: `pending_card_payment` → `pending_transfer`
    3. `eval-00008`: `unable_to_verify_identity` → `**unable_to_verify_identity**`
    4. `eval-00009`: `order_physical_card` → `card_payment_fee_charged`
    5. `eval-00012`: `contactless_not_working` → `card_linking`
  - **종료 및 락 상태**: `.locks/gpu.lock=False`, `.locks/server.pid=False`, `nvidia-smi` `0 MiB / 8,151 MiB`.
- 다음 / 막힌 점:
  - Kaggle 학습 산출물(`artifacts/runs/<run_id>/manifest.json` + `adapter_gguf`) 및 G3 통과 대기 → 이후 A5 **F2L 385행 평가** 및 A6 최종 `results/COMPARE.md` 생성 예정.

## 2026-12-20 20:51 R04/R07/R08/R12/R13 DONE · R15 CLEANUP DONE · R03(B0L) IN PROGRESS
- 한 일:
  - **R04 DONE**: `serve/common.ps1` `Assert-GpuLockPresent`가 락 파일 내용의 소유자 접두사(`antigravity`)를 검증하도록 수정, `start_polystrata.ps1`/`start_llamacpp.ps1`의 `-SkipGpuLockCheck` 제거.
  - **R07 DONE**: `bench/eval.py`에서 `server_args` 저장 시 `<QWEN4_GGUF_DIR>` 치환 및 저장소 기준 상대 경로화 적용. `results/B0-polystrata-base/metrics.json`, `results/COMPARE.md`, `docs/status/antigravity.md`의 절대 경로 제거.
  - **R08 DONE**: `results/smoke-polystrata-base/`를 `outputs/smoke/`로 이동. `bench/eval.py`가 `--out` 폴더명 ≠ `eval_id` 및 `results/` 하위 `--limit` 실행을 거부하도록 수정하고 `results/COMPARE.md` 재생성 (R09 "작업 중 측정 (하한)" 표기 포함).
  - **R12/R13 DONE**: `.venv-bench`에 `jsonschema` 설치 및 `bench/requirements.txt` 반영, `bench/manifest.py` 수동 검증 사본 제거 및 `read_local_env` `utf-8-sig` 적용.
  - **R03 (llama.cpp 설치)**: `third_party/llama.cpp`에 CUDA 13 Windows 빌드 설치 (`llama-server --version`: `1.2.0-dev (build 13536, commit 165d8a2fe)`, Clang 22.1.8 Windows x86_64). `configs/serve.json`에 `--jinja -fa on --cache-type-k q8_0 --cache-type-v q8_0 --n-cpu-moe 40` 설정.
  - **R15 (19:15 B0L 1차 시도 중단 및 잔여 락 정리)**:
    - 19:15에 `antigravity A5-B0L` 락을 잡고 `llama-server` (PID 25048) 기동. 로그(`.locks/llamacpp-server.err.log`)상 8초 만에 로드 완료, 첫 요청(458 토큰) prefill 29.4초(`15.56 tok/s`), 2~3번째 요청은 LCP 접두사 캐시로 약 1초/요청으로 처리되었으나, 기동 41초 뒤 4번째 요청(`task 20`) 중 오류 메시지 없이 종료됨. (오류 로그가 없어 정확한 원인은 단정 불가하나, 실행 세션/샌드박스 명령 종료에 따른 자식 프로세스 종료 또는 메모리 압박에 의한 외부 종료로 추정.)
    - 20:49 점검: `Get-Process -Id 25048` 미실행, `nvidia-smi` **`0 MiB / 8,151 MiB` (프로세스 없음)** 확인 후 `.locks/gpu.lock`과 `.locks/server.pid` 제거 완료.
- 검증:
  - `.venv-bench\Scripts\python.exe -m unittest discover -s tests/bench -v`: **16/16 PASS (0.262s)**.
  - `third_party/llama.cpp/llama-server.exe --version`: `version: 1.2.0-dev (build 13536, commit 165d8a2fe)`.
  - 잔여 락 정리 후 `.locks/gpu.lock`, `.locks/server.pid` 미존재 및 `nvidia-smi` `0 MiB` 확인.
- 다음 / 막힌 점:
  - 시작 직전 가용 RAM 확인(`0.87 GiB / 31.43 GiB`) 후 GPU 락 재획득 → `llama-server` 기동 → **B0L 385행 평가(`results/B0L-llamacpp-base/`)** 재실행 예정.

## 2026-12-20 18:12 A3 DONE · READY FOR REVIEW: G2
- 한 일:
  - Codex X1 완료(`data/processed/eval.jsonl` 385행, `labels.json` 77라벨) 및 GPU 유휴 상태 확인 후 `.locks/gpu.lock` 획득.
  - `serve/start_polystrata.ps1`로 베이스 모델(`127.0.0.1:8080`) 기동 후 **A3 정식 385행 베이스라인 평가(`results/B0-polystrata-base/`)** 실행 완료 (`681.3 s` 소요).
  - `bench/compare.py`로 초기 `results/COMPARE.md` 생성 확인.
  - 측정 종료 후 `serve/stop_server.ps1`로 서버 종료 → `nvidia-smi` **`0 MiB / 8,151 MiB (0%)`** 확인 → `.locks/gpu.lock` 해제 완료.
- 검증 (G2 리뷰 체크리스트):
  - **실제 서버 실행 인자**: `--model <QWEN4_GGUF_DIR>/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf --max-context 8192 --expert-profile third_party/PolyStrata-data/packs/qwen4-qwen4-35b-a3b-ud-q4_k_xl/expert-profile.txt --kv q8_0 --vram-reserve-mib 640 --threads 15 --cold-q2-lut --tail-skip 4 --defer-rank 4`
  - **Thinking 비활성화 필드**: `chat_template_kwargs: {"enable_thinking": false}` (I5 일치, 단건 검증에서 `reasoning_content: null`, 본 평가 `valid_rate=0.9870`로 thinking 누출 없음).
  - **Greedy 재현성**: 10건 × 2회 `exact_match=true`, `mismatches=[]` (A1 완료).
  - **B0 정식 385행 결과** (`results/B0-polystrata-base/metrics.json`, `predictions.jsonl` 385행):
    - `n = 385`
    - `eval_sha256 = 68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9` (Codex X1 해시와 일치)
    - **`accuracy = 0.719481` (71.95%, 277/385)**
    - **`valid_rate = 0.987013` (98.70%, 380/385)**
    - `latency_ms_p50 = 1675.112 ms`, `latency_ms_p95 = 2307.534 ms`
  - **B0 속도** (`results/B0-polystrata-base/speed.json`, PolyStrata 네이티브 2회차):
    - `short` (33 in / 256 out): `decode 37.4 tok/s`, `prefill 36.2 tok/s`, `TTFT 0.928 s`, peak VRAM `7.02 GiB`, peak RAM `28.06 GiB`
    - `long-2000` (2,959 in / 256 out): `decode 29.0 tok/s`, `prefill 204.7 tok/s`, `TTFT 14.508 s`, peak VRAM `7.01 GiB`, peak RAM `28.32 GiB`
    - API 스트리밍 (`speed_api.json`): warm `medium#2` `decode 58.59 tok/s`, `TTFT 102.1 ms`, peak VRAM `6.24 GiB`
  - **오답 예시 5개** (`label` → `prediction`):
    1. `eval-00006`: `pending_card_payment` → `pending_transfer`
    2. `eval-00008`: `unable_to_verify_identity` → `lost_or_stolen_phone`
    3. `eval-00009`: `order_physical_card` → `card_payment_fee_charged`
    4. `eval-00012`: `contactless_not_working` → `card_linking`
    5. `eval-00017`: `declined_cash_withdrawal` → `atm_support`
- 다음 / 막힌 점:
  - **READY FOR REVIEW: G2** (Claude G2 리뷰 대기).
  - **A4/A5 보류**: Codex X3/X4 (`manifest.json` + `merged_gguf` 또는 `adapter_gguf`) 및 G3 리뷰 완료 후 F1(또는 A5 llama.cpp) 평가 → A6 최종 `results/COMPARE.md` 생성 예정.

## 2026-12-20 03:35 A0/A1/A2(fixture)/A3(speed) DONE · A3(385-row B0) BLOCKED on X1
- 한 일:
  - 베이스 모델 및 gitignore 확인: `<QWEN4_GGUF_DIR>` 내 샤드 2개 확인 (`shard1`: `24,719,106,144` bytes / 23.021 GiB, `shard2`: `11,520,258,240` bytes / 10.729 GiB, 합계 `36,239,364,384` bytes = 36.24 GB). `configs/local.env` 설정 일치 및 `git check-ignore` 확인 (`.gitignore:16:configs/local.env`, `.gitignore:2:*.gguf`).
  - **A0 완료**: `third_party/PolyStrata`를 prebuilt CUDA 13 엔진 릴리즈 태그 `v0.2.20-poly.16` (`bb3381b`)로 전환 후 `serve/setup_polystrata.ps1` 실행 (`main` 브랜치는 릴리즈 아카이브 404로 VS BuildTools 컴파일 폴백을 시도하므로 `setup_polystrata.ps1`에 `-ReleaseTag v0.2.20-poly.16` 고정). `--inspect`에서 `Qwen4-35B-A3B` (`qwen4exp`, `q4_lite`, `MTP/nextn Q5_K 100%`) 인식, prebuilt CUDA 13 `strata-poly.exe` (`sm_120`, SHA-256 검증) + `nvidia-cublas 13.0.2.14` / `nvidia-cuda-runtime 13.0.96` 설치, 토크나이저 추출 완료. `third_party/` 내 신규 `.gguf` 0건 검증.
  - **A1 완료**: GPU 락 획득 후 `serve/start_polystrata.ps1`로 `127.0.0.1:8080` 기동. 실제 실행 인자: `--model <QWEN4_GGUF_DIR>/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf --max-context 8192 --expert-profile third_party/PolyStrata-data/packs/qwen4-qwen4-35b-a3b-ud-q4_k_xl/expert-profile.txt --kv q8_0 --vram-reserve-mib 640 --threads 15 --cold-q2-lut --tail-skip 4 --defer-rank 4`. 첫 기동 시 cold T-MAC LUT (`.tmaclut`, 9.61 GiB) 생성 포함 75.7s, 캐시 후 재기동 ~15s. 로드 시 VRAM `6,412 MiB / 8,151 MiB` (전문가 1,754/10,496 VRAM 적재, MTP window 8 활성).
  - **OpenCode `modelID` 확인**: `GET /v1/models`에서 `id: "qwen4-35b-a3b-ud-q4_k_xl"`, `max_model_len: 8192`, `supported_reasoning_efforts: ["none", "low", "medium", "high", "xhigh"]` 확인 → `configs/serve.opencode.jsonc` 반영 확인.
  - **A2 픽스처 평가 완료**: `results/smoke-polystrata-base/` (`contracts/examples/eval.sample.jsonl` 3행).
  - **A3 속도 측정 완료**: `bench/speed.py` 경로/스레드 버그 수정 후 PolyStrata 네이티브 벤치마크 2회 실행(2회차를 `results/B0-polystrata-base/speed.json` 저장) 및 API 스트리밍 TTFT/TPS 측정(`results/B0-polystrata-base/speed_api.json`).
  - **서버 종료 및 GPU 반환**: `serve/stop_server.ps1` 실행 → `nvidia-smi` `0 MiB / 8,151 MiB (0%)` 확인 → `.locks/gpu.lock` 해제 완료.
- 검증:
  - Thinking 비활성화 (동작 필드: `chat_template_kwargs: {"enable_thinking": false}`): 단건 I5 요청 결과 `content="lost_or_stolen_card"`, `reasoning_content=null`, `completion_tokens=6`, `latency_ms=3826.4` (thinking 누출 없음).
  - Greedy 재현성 (10건 × 2회, `temperature=0`, `max_tokens=32`): `exact_match=true`, `mismatches=[]` (10/10 완전 일치).
  - A2 픽스처 평가 (`results/smoke-polystrata-base/metrics.json`): `n=3`, `accuracy=1.0000` (3/3), `valid_rate=1.0000`, `latency_ms_p50=1748.368`, `latency_ms_p95=1844.555` (오답 0건).
  - A3 PolyStrata 네이티브 속도 (`results/B0-polystrata-base/speed.json`, 2회차; 1회차는 short `24.9` / long-2000 `28.5 tok/s`):
    - `short` (33 in / 256 out): TTFT `0.928 s`, prefill `36.2 tok/s`, decode **`37.4 tok/s`**, cache hits `82.6%`, MTP acc `78.7%`, peak VRAM `7.02 GiB`, peak RAM `28.06 GiB`.
    - `long-2000` (2,959 in / 256 out): TTFT `14.508 s`, prefill `204.7 tok/s`, decode **`29.0 tok/s`**, cache hits `81.5%`, MTP acc `59.7%`, peak VRAM `7.01 GiB`, peak RAM `28.32 GiB` (`8000`은 8192 문맥 초과로 PolyStrata가 자동 스킵).
  - API 스트리밍 속도 (`results/B0-polystrata-base/speed_api.json`, `max_tokens=128`, thinking off): `ttft_ms_p50=106.0 ms` (`short#1 87.1 ms`, `short#2 109.9 ms`, `medium#2 102.1 ms`), `decode_tok_s_mean=41.74 tok/s` (warm `medium#2`: **`58.59 tok/s`**, peak VRAM `6.24 GiB`; 전체 peak VRAM `6.78 GiB`).
  - 참고 (RAM 상태): 측정 시점 호스트 RAM 여유가 부족해(`0.49 GiB` avail) `strata-poly`가 `1024 MiB` hot budget만 RAM에 유지하고 나머지는 파일 캐시에서 읽음. 무거운 앱 종료 시 공식 실측(`60.3–68.2 tok/s`)에 더 근접할 것으로 예상.
  - 단위 테스트 (`.venv-bench\Scripts\python.exe -m unittest discover -s tests/bench -v`): **12/12 PASS (0.308s)**.
- 다음 / 막힌 점:
  - **A3 정식 385행 베이스라인 평가(`results/B0-polystrata-base/metrics.json`) 대기**: `data/processed/eval.jsonl` 및 `labels.json`이 Codex X1 네트워크 차단으로 아직 미생성. X1 완료 후 B0 385행 실행 뒤 `READY FOR REVIEW: G2` 보고 예정.
  - **A4 보류**: Codex X4 (`manifest.json` + `merged_gguf` / `adapter_gguf`) 완료 대기.

## 2026-12-20 01:25 A0(clone)/A1/A2/A4/A5/A6 IMPL DONE · BLOCKED: model download
- 한 일:
  - 공식 문서 및 소스 확인: `simplexai-labs/PolyStrata`를 `third_party/PolyStrata`에 clone하고 `docs/models/qwen4.md`, `docs/INSTALL.md`, `docs/BACKENDS.md`, `terminal/setup.py`, `terminal/serve/frontend.py`, `terminal/polystrata.py`, `engine/src/poly/` 직접 확인. OpenCode 공식 `https://opencode.ai/docs/models/` 및 V2 스키마 `https://opencode.ai/config.json` 확인.
  - 추론·최적화·OpenCode 설정 작성: `configs/serve.json` (RTX 5060 Laptop 8GB / 32GB RAM 기준 `127.0.0.1:8080`, `--max-context 8192 --kv q8_0 --vram-reserve-mib 640 --cold-q2-lut --tail-skip 4 --defer-rank 4`, `--cold-lut`/`--lock-experts` 비활성), `configs/serve.opencode.jsonc` (OpenCode V2 `providers` + `@opencode/ai/providers/openai-compatible` + `no-think`/`low`/`high` variants).
  - 서빙 스크립트 및 가이드 작성: `serve/common.ps1`, `serve/setup_polystrata.ps1` (A0, `--custom-gguf` + `--no-start`, 다운로드 방지 가드), `serve/start_polystrata.ps1` (A1/A4, GPU 락 검사, `127.0.0.1` 강제, `-RunDir` I4 manifest 자동 검증, `-NoDraft`/`-RamExpertsMib` 지원), `serve/stop_server.ps1` (`.locks/server.pid` 프로세스 트리 종료 및 `nvidia-smi` 확인), `serve/start_llamacpp.ps1` (A5 대체 경로 `127.0.0.1:8081` + `--lora`), `serve/README.md` (설치·실행·최적화·LoRA/병합 호환성·OpenCode 연동 정리).
  - 벤치마크·평가·비교 구현 (`.venv-bench`, Python 3.12.10, 표준 라이브러리 전용): `bench/client.py` (OpenAI 호환 비스트리밍/SSE 스트리밍 클라이언트, TTFT/TPS, greedy 재현성 확인), `bench/speed.py` (PolyStrata `benchmark --json` 2회 실행 후 2회차 저장 + 엔진 무관 API 스트리밍 TTFT/TPS 측정), `bench/manifest.py` (INTERFACE.md I4 소비자 검증 3항목), `bench/eval.py` (A2, I5 채점·중단 후 재실행 중복 방지·I6 `metrics.json`), `bench/compare.py` (A6, 동일 엔진·동일 `eval_sha256` 쌍만 비교, flips 계산, PolyStrata 전용 속도 표).
  - 테스트 작성: `tests/bench/test_scoring.py`, `tests/bench/test_client_speed.py`, `tests/bench/test_manifest.py`, `tests/bench/test_compare.py`.
- 검증:
  - `.venv-bench\Scripts\python.exe -m unittest discover -s tests/bench -v`: **11/11 PASS (0.185s)** (`<think>` 제거, 대소문자/따옴표 미보정 정확 일치, `eval.py` 중단 후 재실행 중복 0건, SSE TTFT/TPS, manifest 스키마+신원 3종, `compare.py` 동일 엔진 쌍 및 교차 엔진 차이 미계산).
  - PowerShell 5.1 AST 파싱 검사 (`serve/*.ps1` 5개): **0 parse errors**.
  - `serve/setup_polystrata.ps1 -CloneOnly`: `third_party/PolyStrata` 존재 확인, 신규/미추적 `.gguf` **0건** (상류 저장소에 tracked된 483KB/2.7KB 테스트 픽스처 2개 외 없음).
  - `serve/start_polystrata.ps1 -DryRun` 및 `serve/start_llamacpp.ps1 -DryRun`: 임시 mock `local.env` 기준 예상 인자 및 `127.0.0.1` 바인딩 정상 생성 확인.
  - `configs/serve.json`, `configs/serve.opencode.jsonc`: JSON 파싱 및 스키마 키 검증 통과.
- 기술 검토 요약:
  - **Thinking 비활성화**: PolyStrata `terminal/serve/frontend.py` (L246, L897–912) 소스 확인 결과 `chat_template_kwargs: {"enable_thinking": false}` (I5)와 `reasoning_effort: "off"` 모두 Qwen4 템플릿의 `enable_thinking=False`로 매핑됨 (실제 모델 기동 후 A1에서 실측 재확인 예정).
  - **LoRA / 병합 GGUF 호환성**: `strata-poly` 엔진 소스(`engine/src/poly/`)에 일반 런타임 LoRA 로딩 없음 → 학습본은 Codex(X4)의 동양자화 병합 GGUF를 `--custom-gguf`로 로드(F1). 병합본에 MTP 헤드(`blk.40`) 누락 시 `-NoDraft` 필요(B0도 동일 조건 재측정). 병합 불가/실패 시 `serve/start_llamacpp.ps1` (llama.cpp PR #33626+, `--lora`)로 `B0L`/`F2L` 전환.
- 다음 / 막힌 점:
  - **BLOCKED: model download** — `configs/local.env` 미존재 및 베이스 GGUF 다운로드 진행 중. 모델 실행 및 GPU 작업은 보류.
  - 모델 다운로드 완료 + `configs/local.env` 작성 + Codex X2 스모크(`.locks/gpu.lock` 해제) 이후: `serve/setup_polystrata.ps1` (A0 `--inspect` + prebuilt CUDA 13 `strata-poly` 설치) → GPU 락 획득 후 무거운 앱 종료 안내 → A1 서버 기동·thinking/greedy 검증 → A3 베이스라인 B0 (`eval.py` + `speed.py`) → `READY FOR REVIEW: G2`.
