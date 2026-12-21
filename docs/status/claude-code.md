# Claude status

## 2026-12-21 16:40 README 흐름 정리 DONE
- 한 일: 사용자 요청으로 README의 "실행 방법" 절을 지우고, "흐름"의 ASCII 그림을 단순한 Mermaid 그림으로 바꿨다 (J21).
- 검증: mermaid.ink로 렌더링해 문법 오류 없음, 라벨 줄바꿈 확인. README의 나머지 링크와 그림 경로는 그대로다.
- 다음 / 막힌 점: 로컬 커밋만 했다. GitHub push는 사용자 확인 뒤.

## 2026-12-21 16:20 GitHub push DONE
- 한 일: 사용자가 준 GitHub 저장소를 `origin`으로 등록하고 `main`에 push했다 (사용자 요청, 반례 검사 통과 뒤). 원격에는 GitHub이 만든 첫 커밋 (README 2줄)이 있었다. 강제 push로 지우지 않고 병합했으며 README는 로컬 것을 남겼다 (`235e720`). rebase는 문서에 적힌 커밋 해시를 바꾸므로 쓰지 않았다.
- 검증: 병합 커밋의 트리가 `a62c772`와 같다 (`git diff HEAD^1 HEAD` 비어 있음). `git ls-remote origin main`이 로컬 HEAD와 같다. README의 링크와 그림 10개가 push된 트리에 모두 있다.
- 다음 / 막힌 점: 없음. AGENTS.md의 push 금지 규칙은 에이전트용이라 그대로 둔다.

## 2026-12-21 12:30 R23 해결 · README 반례 검사 DONE
- 한 일: Codex 파일 25개를 `[codex]`로 커밋했다 (`78c353e`, 사용자 요청). README를 다른 에이전트 2개에게 원본과 대조시키고, 지적을 원본에서 다시 확인해 고쳤다 (틀린 주장 6, 근거 없는 주장 4, 빠진 실험 1, 덜 정확한 표현 다수). REVIEW R23, R24와 그림 2, 6의 설명도 같이 고쳤다.
- 검증: `tests/train` 9개, `train` 11개 통과. 커밋 19개 이력과 새 파일에 사용자 폴더 경로, 이메일, 토큰, 1 MB 넘는 산출물 없음. 2차 대조: 새로 쓴 주장 38개 중 틀린 것 0.
- 다음 / 막힌 점: push할 원격 저장소가 없다 (`git remote` 비어 있음, `gh` 없음). 사용자에게 주소를 받는다.

## 2026-12-21 11:40 README 실험 보고서 DONE
- 한 일: README를 다시 구성했다. 한눈에 보기, 실험 16개 표, 장별 그래프 6개 (`docs/assets/fig*.png`), 실패와 복구 표, 실행 방법. 그래프는 `docs/assets/figures.py`로 다시 만든다 (`.venv-docs`, matplotlib).
- 검증: 스크립트가 원본 metrics, predictions에서 다시 센 값이 기존 수치와 같다 (B0L 265, F2L 299, 형식만 고침 12, 분류 29, 새로 틀림 7, 관대 B0L 280). 그래프 6개를 열어 겹침과 잘림을 확인했다.
- 다음 / 막힌 점: R23 (Codex 파일 커밋)은 그대로다.

## 2026-12-21 11:00 R24 재현성 확인 DONE
- 한 일: 같은 조건에서 PolyStrata 385행을 한 번 더 돌리게 했다 (`outputs/r24-repeat/`). README, REVIEW R24, 일지 J18의 원인 설명을 고쳤다.
- 검증 (실측, 직접 대조): 281/385 (72.99%). 10:39 실행과 답 19개, 앱이 열린 12-20 실행과 28개가 다르다. llama.cpp는 같은 재측정에서 0개였다. "앱이 열려 정확도가 낮았다"는 추정은 지지되지 않는다. 흔들림의 원인은 서버를 띄울 때마다 바뀌는 전문가 배치다. 엔진 로그 (`third_party/PolyStrata/terminal/strata-*.log`)에서 VRAM의 전문가 1,700 대 1,730, PCIe 측정 3.6 대 28.2 GB/s를 직접 확인했다. 처음에는 `.locks/`의 서버 로그만 봐서 배치 기록을 놓쳤다. 락 해제 확인.
- 다음 / 막힌 점: Antigravity status의 "R09 가설 실증" 문구를 고쳐 달라고 요청한다. R23 (Codex 파일 커밋)은 그대로다.

## 2026-12-21 10:50 R24 엔진 속도 공정 재측정 DONE
- 한 일: 사용자 승인으로 Chrome, Slack, Zoom을 닫아 가용 RAM 9.5 → 19.4 GiB. Antigravity의 `serve/run_r24_bench.ps1`을 읽고 설정을 대조한 뒤 GO. README 결과 표에 엔진 속도를 넣고, REVIEW R24와 일지 J18을 적었다.
- 검증 (실측, 직접 대조): PolyStrata 283/385 다시 셈 (73.51%), 지난번 대비 답 31개 다름. 같은 조건의 생성 속도 PolyStrata 80.7, llama.cpp 34.8 tok/s. 385행 지연 p50/p95 PolyStrata 516/609, llama.cpp 358/870 ms. COMPARE 4절 = 원본 json. 락 해제 확인. Antigravity 커밋 `40da87f`.
- 다음 / 막힌 점: PolyStrata 답이 RAM 배치 때문에 바뀌는지 가르려면 같은 조건에서 한 번 더 돌린다 (사용자 결정). R23 (Codex 파일 커밋)은 그대로다.

## 2026-12-21 03:10 R20 해결 · R23 절반
- 한 일: Codex의 R20 결과와 Antigravity의 커밋 `1670cce`를 확인했다.
- 검증 (실측, 직접 실행): `train/export_only.py`를 다시 돌리면 GGUF SHA-256 `ae9c375d…`가 같고, 기존 GGUF와 manifest의 해시가 실행 전후로 같다. `tests/train` 9, `train` 11 통과. `1670cce`는 31개 파일이 모두 Antigravity 경로이고, 사용자 경로, 비밀값, 큰 파일이 없다.
- 다음 / 막힌 점: Codex 파일 커밋은 Codex 세션의 `.git` 쓰기 권한이 막혀 있어 사용자가 처리해야 한다.

## 2026-12-21 03:12 G4 통과 (조건 R20, R23)
- 한 일: Antigravity가 B0L을 같은 조건으로 다시 쟀다 (R22). COMPARE를 metrics, 직접 재집계와 대조했다. README에 결과 표, 학습 실측, 실행 명령을 넣고 흐름도를 실제 경로 (llama.cpp `--lora`)로 고쳤다.
- 검증 (실측): B0L 재측정은 385개 예측이 이전과 모두 같다. 같은 조건의 지연 p50/p95는 B0L 358/870 ms, F2L 369/849 ms다. COMPARE 2절은 정확도 +8.83 pp, 전환 41 / 7 / +34로 내 재집계와 같다.
- 다음 / 막힌 점: Codex가 R20 (복구 코드를 `train/`으로)을 하는 중이다. 끝나면 GGUF SHA-256이 같은지 확인한다. R23 커밋.

## 2026-12-21 03:10 G1 통과 · G3 통과 · G4 진행 중
- 한 일: 밤 실행 결과 점검. 학습은 성공했고 내보내기 (R20)와 F2L 첫 시도 (R21)가 실패했다. 두 에이전트에게 복구를 맡겼다. F2L을 실행했다. REVIEW에 "밤 실행 점검"과 R18~R23을 적었다.
- 검증 (실측, 직접 실행): manifest 스키마 통과. 베이스 샤드 크기와 데이터 해시 3개 일치. `train/train.py --verify-run` 통과. llama-server `/lora-adapters`에서 어댑터 id 0, scale 1.0. predictions를 직접 다시 세어 B0L 265/385, F2L 299/385로 metrics와 일치.
- 다음 / 막힌 점: Antigravity가 B0L을 같은 조건으로 다시 재는 중 (R22) → COMPARE 재생성 → G4와 README 결과 요약. Codex는 R20 복구 코드를 `train/`으로 옮긴다. 두 에이전트의 새 파일 커밋 (R23).

## 2026-12-21 00:34 밤 실행 시작 · IN PROGRESS
- 한 일: 사용자가 자러 가며 맡겼다. 앱을 정리해 가용 RAM을 3.2에서 19.3 GiB로 늘렸다. 두 야간 스크립트를 리뷰해 2건을 고치게 했다. Herdr 새 창에서 `.\train\run_night.ps1; .\serve\run_night_eval.ps1`을 00:34:09에 시작했다. run_id `20261221-0034-night-09842198`.
- 리뷰 수정 1 (Antigravity): PowerShell 5.1에서 `$ErrorActionPreference='Stop'`과 `& $py ... 2>&1`을 같이 쓰면 stderr 첫 줄에서 예외가 난다 (이 PC에서 재현). 경고 한 줄에 F2L이 끊길 수 있었다. `Invoke-NativeCommand`로 바꾸고 exit 0/3 경우를 검증했다.
- 리뷰 수정 2 (Codex): 전체 시간 상한 5 → 6시간. s/step 180이면 모델 로드 두 번과 eval 100행 평가 두 번까지 합쳐 약 4.6시간이다 (내 설계 누락).
- 검증 (실측): `train` 10, `tests/train` 9, `tests/bench` 16 통과. 시작 시 락 없음, VRAM 0 MiB. 시작 후 Unsloth 배치는 임베딩 0.95 GiB + 디코더 40층 중 37층 (20.11 GiB)을 RAM에, 나머지를 GPU에 두었다. 가용 RAM은 90초 만에 3~4 GiB로 내려간 뒤 멈췄다.
- 다음 / 막힌 점: 아침에 `night_summary.json`, `outputs/night/eval_summary.json` 확인 → G3, G4. Docker (다른 프로젝트의 postgres)를 멈춰 RAM 약 2.5 GiB를 더 비우는 일은 자동 모드 안전 장치에 막혀 사용자 확인이 필요하다.

## 2026-12-20 20:15 후속 점검 1 DONE · G2 통과
- 한 일: R1 수정 확인 → `docs/REVIEW.md` 후속 점검 1. 새 발견 R15 (남은 GPU 락), R16 (Codex 토큰 수 측정 경로), R17 (입력 ZIP). 두 지시문에 P0-4 추가. `.gitignore`에 `notebooks/*.zip`.
- 검증 (실측): `tests/bench` 16/16. 커밋 대상 파일에 사용자 폴더 경로 0건. 락은 `antigravity A5-B0L 19:15`인데 PID 25048은 없고 VRAM 0 MiB. eval-00000 len(P)는 Unsloth 보정 경로 458 = llama.cpp 서버 로그 458 (Codex 보고 619).
- 다음 / 막힌 점: 사용자가 Antigravity 상태를 확인해야 B0L이 풀린다. Codex P0-4 뒤 사용자가 Kaggle 스모크 → G1.

## 2026-12-20 결정: 학습은 Kaggle
- 이유: 사용자가 다른 작업 때문에 앱을 닫을 수 없다. 앱이 열린 상태로는 로컬 학습이 RAM 보호 기준에 걸린다 (R01).
- 바뀐 것: Codex 지시문을 Kaggle 중심으로 개정했다 (R02, R06이 P0). Antigravity는 B0L을 바로 돌릴 수 있다. 학습본 비교는 llama.cpp B0L↔F2L로 한다.

## 2026-12-20 리뷰 R1 DONE · G2 조건부 통과
- 한 일: Codex, Antigravity 코드 전체 리뷰 → `docs/REVIEW.md` (발견 14건: 차단 3, 높음 4, 중간 4, 낮음 3). 수정 지시문 `docs/handoff/codex-fixes-r1.md`, `docs/handoff/antigravity-fixes-r1.md`. INTERFACE I6에 규칙 2줄 (results 폴더 = 전체 eval만, server_args 절대 경로 금지), AGENTS.md에 락 소유자 확인 규칙.
- 검증 (실측): `tests/train` 9/9, `tests/bench` 12/12 통과. data 해시 3개 = Codex status = B0 metrics. B0 385행 재집계: 정답 277, valid 380, `<think>` 0건, 무효 5건은 라벨 오기 4 + 마크다운 1. 모델 샤드는 한 벌 (중복 다운로드 없음). `.locks/`에 락 없음. 커밋 대상 4개 파일에 사용자 폴더 절대 경로.
- G2: 조건부 통과. 조건은 R07, R08 수정 후 커밋, 속도 재측정 (R09).
- 다음 / 막힌 점: 학습 0 step (R01). 사용자가 앱을 닫은 뒤 Codex의 1 step → 스모크 → G1.

## 2026-12-20 C0 DONE
- 한 일: 공식 문서 3종 검토, 하루 범위 설계, 디렉토리 구조, README.md, AGENTS.md, CLAUDE.md, .gitignore, docs/PLAN.md, docs/TASKS.md, docs/INTERFACE.md, contracts/, handoff 문서 2개. `git init` (커밋 없음).
- 검증: `contracts/run_manifest.schema.json`을 jsonschema 4.x (Draft 2020-12)로 검사. 예시 manifest 통과. 절대 경로, 역슬래시 경로, 필드 누락은 거부. `merged_gguf: null` 허용. 샘플 JSONL이 I2 규칙 (역할 순서, label ∈ labels, system 동일, assistant == label)을 만족.
- 환경 확인: RTX 5060 Laptop 8151 MiB, 드라이버 592.01, C: 여유 402GB, Python 3.12.10, WSL Ubuntu 없음 (docker-desktop만).
- 다음 / 막힌 점: 모델 다운로드 위치를 찾지 못함 (HF 캐시, 사용자 폴더, D:, E:에 `*qwen4*` 없음). 사용자가 `configs/local.env`를 채워야 X2, A1이 시작된다.
