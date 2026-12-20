# 오늘 밤 로컬 실행 (12-20)

목표: 사용자가 PC를 비우는 동안 이 노트북 (VRAM 8GB, RAM 32GB)에서 학습, B0L, F2L을 끝낸다. 사용자는 자기 전에 명령 하나만 실행한다. 아침에 Claude가 G3 리뷰를 한다.

## 왜 바뀌었나

- 지난 로컬 시도는 VRAM 때문이 아니라 RAM 때문에 멈췄다. 시작할 때 가용 RAM이 1.8 GiB였다. 가중치를 읽는 27초 만에 0.27 GiB까지 떨어졌고, 보호 기준에 걸렸다. VRAM은 최대 204 MiB만 썼다 (Codex 보고).
- 사용자가 오늘 밤 PC를 비울 수 있다. 그래서 원래 목표인 로컬 학습으로 돌아간다. Kaggle (Codex P0-5)은 보류한다. 밤 실행이 실패하면 그때 쓴다.

## 구조

- 긴 작업은 에이전트 세션 밖에서 돈다. 사용자가 일반 PowerShell 창에서 직접 실행한다. 에이전트 도구의 시간 제한이나 세션 종료에 묶이지 않게 하려는 것이다 (R15에서 llama-server가 41초 만에 꺼진 원인은 아직 모른다).
- 사용자가 실행할 명령:
  ```powershell
  .\train\run_night.ps1; .\serve\run_night_eval.ps1
  ```
- 두 스크립트는 서로 import하지 않는다. 연결은 `manifest.json` (INTERFACE I4)뿐이다.
- 앞 스크립트가 실패해도 뒤 스크립트는 돈다. B0L은 학습 결과와 무관하게 돌고, F2L은 검증된 manifest가 있을 때만 돈다.
- 두 스크립트 모두 GPU 락을 잡고, 어떤 이유로 끝나든 `finally`에서 푼다.

## G1 사전 승인 (Claude)

사용자가 자는 동안 G1 리뷰를 기다릴 수 없다. 그래서 아래 기준을 모두 만족하면 G1을 통과한 것으로 본다. 스크립트가 기계적으로 판정한다. 아침에 Claude가 G3에서 다시 확인한다.

| 기준 | 값 |
|---|---|
| R16 토큰 검사 | `activate_my_card` 3토큰, eval-00000 len(P) 458 |
| 스모크 | 5 step 완료, loss 5개 모두 유한값 |
| 보호 기준 | RAM 보호 기준이 한 번도 걸리지 않음 |
| 속도 | s/step (첫 step 제외 평균) ≤ 180 |
| 본 학습 step | `max_steps = clamp(floor(5400 / s_per_step), 60, 300)` |

- s/step 상한을 원래 G1의 45에서 180으로 올렸다. 밤에는 시간이 있기 때문이다. 180이면 60 step에 3시간이다.
- 하나라도 어기면 본 학습을 하지 않고 이유를 요약 파일에 적는다.

## Codex: `train/run_night.ps1`

1. 가용 RAM을 기록한다. 16 GiB 미만이면 시작하지 않는다 (앱이 덜 닫혔다는 뜻이다).
2. GPU 락을 잡는다 (`codex night <시각>`). 이미 있으면 종료한다.
3. R16 토큰 검사 (P0-4).
4. 스모크 5 step.
5. 위 G1 사전 승인 기준으로 판정하고 `max_steps`를 정한다.
6. 본 학습. 모델을 다시 올리지 않고 이어서 할 수 있으면 그렇게 한다 (필수는 아니다).
7. 어댑터 GGUF (q8_0)와 manifest (`merged_gguf: null`)를 내보내고 `--verify-run`을 통과시킨다.
8. 전체 시간 상한은 6시간이다. 넘으면 멈춘다.
   - 12-21 00:45 개정 (5 → 6시간): 본 학습은 모델을 다시 올리고, 학습 전후로 eval 100행을 평가한다. s/step이 180이면 스모크, 60 step, 평가 두 번, 로드 두 번을 합쳐 약 4.6시간이다. 5시간으로는 여유가 없었다.
9. 결과
   - `artifacts/runs/<run_id>/night.log`: 전체 출력.
   - `artifacts/runs/<run_id>/night_summary.json`: 단계별 성공 여부, 시간, 가용 RAM (시작, 최소), 최대 VRAM, s/step, max_steps, 첫 loss와 마지막 loss, 실패 이유.
- **R05를 같이 고친다.** Triton 한글 경로 우회 (상대 캐시 경로, 프로세스 전용 임시 폴더)를 Git 밖 `.venv-train/probe_local.py`에서 추적되는 코드로 옮긴다. 저장소 경로에 한글이 있어서 밤 실행에 꼭 필요하다.
- **지금 확인할 것 (GPU 없이)**: `-DryRun`으로 단계 흐름을 모의 실행한다. 중간 단계가 실패해도 락이 풀리는지, 요약 파일이 생기는지 확인한다.
- 보호 기준 (가용 RAM 512 MiB)은 낮추지 않는다.

## Antigravity: `serve/run_night_eval.ps1`

0. 먼저 R15를 정리한다 (`antigravity-fixes-r1.md` P0-4). B0L은 지금 앱이 열린 상태에서 한 번 시도해도 된다. 385행이 끝나면 밤 스크립트가 B0L을 건너뛴다.
1. 가용 RAM을 기록한다. GPU 락이 남아 있으면 기다리지 않고 종료한다.
2. **B0L**: `results/B0L-llamacpp-base/`에 385행이 이미 있으면 건너뛴다. 없으면 llama-server 기동 → `bench/eval.py` 385행 → 서버 종료.
3. **F2L**: `artifacts/runs/` 아래 가장 최근 run의 manifest가 `bench/manifest.py` 검증을 통과할 때만 실행한다. `--lora <adapter_gguf>`로 기동 → eval → `results/F2L-llamacpp-<run_id>/` → 서버 종료.
4. `bench/compare.py`로 `results/COMPARE.md`를 다시 만든다.
5. 어떤 이유로 끝나든 서버를 내리고 락을 푼다.
6. 결과: `outputs/night/eval.log`와 `outputs/night/eval_summary.json` (단계별 성공 여부, 시간, 가용 RAM, 실패 이유).
- **지금 확인할 것 (GPU 없이)**: `-DryRun`으로 단계 흐름, 건너뛰기, 실패 시 서버 종료와 락 해제를 확인한다.

## 사용자: 자기 전에

1. 노트북 전원을 연결한다.
2. Windows 설정 → 전원에서 "전원 연결 시 절전 안 함"으로 바꾼다. 덮개를 닫으면 절전되는 설정이면 덮개를 열어 둔다.
3. Windows 업데이트가 밤에 재시작하지 않도록 "업데이트 일시 중지"를 누른다.
4. 앱을 닫는다. Chrome, VS Code, ChatGPT, Antigravity, Aside, Slack, 다른 프로젝트 서버가 대상이다. Codex와 Claude도 닫아도 된다.
5. PowerShell을 열고 저장소 폴더에서 위 명령을 실행한다.
6. 아침에 Claude에게 "밤 작업 확인해줘"라고 한다.

## 준비 완료 조건

두 에이전트가 status에 `READY: night-run`을 적고, 각자 `-DryRun` 출력을 붙인다. 그 전에는 사용자에게 실행하라고 하지 않는다.
