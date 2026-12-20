# Claude status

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
