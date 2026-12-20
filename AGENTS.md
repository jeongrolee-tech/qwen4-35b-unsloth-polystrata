# AGENTS.md

Claude Code, Codex, Antigravity가 이 저장소에서 동시에 작업한다. 모든 에이전트는 작업 전에 이 파일, `docs/PLAN.md`, `docs/INTERFACE.md`, `docs/TASKS.md`의 자기 섹션, `docs/handoff/<자기>.md`를 읽는다.

## 목표

Qwen4-35B-A3B `UD-Q4_K_XL` GGUF에 Unsloth로 LoRA를 학습하고, PolyStrata로 서빙해, 같은 평가셋에서 학습 전후 정확도와 속도를 비교한다. 하루 범위.

## 역할과 소유권

| 에이전트 | 역할 | 쓸 수 있는 경로 |
|---|---|---|
| Claude | 설계, 문서, 인터페이스, 코드 리뷰 | `README.md`, `AGENTS.md`, `CLAUDE.md`, `.gitignore`, `docs/**` (status는 `claude-code.md`만), `contracts/**`, `configs/local.env.example` |
| Codex | Unsloth 학습 파이프라인 | `train/**`, `configs/train.yaml`, `notebooks/**`, `tests/train/**`, `docs/status/codex.md`, 생성물 `data/processed/**`, `artifacts/runs/**` |
| Antigravity | PolyStrata 서빙, 평가, 벤치마크 | `serve/**`, `bench/**`, `configs/serve.*`, `tests/bench/**`, `docs/status/antigravity.md`, 생성물 `results/**`, 설치 `third_party/**` |
| 사용자 | 경로 설정, 모델 다운로드 | `configs/local.env` |

- 다른 에이전트의 파일은 읽기만 한다. 고칠 점은 자기 status 파일에 적는다.
- `contracts/`나 `docs/INTERFACE.md`를 바꿔야 하면 직접 고치지 않는다. 자기 status 파일에 `INTERFACE CHANGE REQUEST:`로 적는다. Claude가 반영한다.
- 학습 코드와 서빙 코드는 서로 import하지 않는다. 연결은 `docs/INTERFACE.md`의 파일 형식뿐이다.

## 절대 규칙

1. **git push 금지.** 로컬 커밋은 자기 경로만 `git add <경로>`로 올린다. `git add -A`, `git add .` 금지. 메시지 앞에 `[claude]`, `[codex]`, `[antigravity]`.
2. **베이스 모델 다운로드 금지.** 모델은 사용자가 이미 받고 있다. `configs/local.env`의 경로만 쓴다. Python은 `HF_HUB_OFFLINE=1`로 실행한다 (데이터 준비 스크립트만 예외). PolyStrata 설정은 반드시 `--custom-gguf`로 기존 파일을 가리킨다. 다운로드가 시작되면 즉시 중단하고 보고한다. 받아도 되는 것: pip 패키지, banking77 데이터셋, PolyStrata 엔진 바이너리와 CUDA 라이브러리, llama.cpp 바이너리.
3. **GPU 작업은 한 번에 하나.** 8GB VRAM과 32GB RAM으로는 학습과 서버를 동시에 못 돌린다. 아래 GPU 락을 따른다.
4. **대용량 파일 커밋 금지.** `*.gguf`, `*.safetensors`, 체크포인트, `artifacts/`, `third_party/`.
5. **비밀값을 파일에 쓰지 않는다.** HF 토큰, API 키.
6. **서버는 `127.0.0.1`에만 연다.** `0.0.0.0` 금지.
7. **thinking 모드는 끈다.** 학습 렌더링과 평가 요청 모두 (`docs/INTERFACE.md` I3, I5).

## GPU 락

GPU 작업 = 모델을 메모리에 올리는 모든 일. 학습, 스모크, 병합, PolyStrata 서버, llama.cpp 서버, 벤치마크.

```powershell
# 잡기: 파일이 이미 있으면 New-Item이 실패한다 = 다른 작업 중. 기다리며 CPU 작업을 한다.
New-Item -ItemType Directory -Force .locks | Out-Null
New-Item -ItemType File .locks/gpu.lock -Value "codex X2 $(Get-Date -Format o)" -ErrorAction Stop

# 풀기: 프로세스가 끝났는지 nvidia-smi로 확인한 뒤, 실패했어도 반드시 지운다.
Remove-Item .locks/gpu.lock
```

- 남의 락은 지우지 않는다. 주인이 멈춘 것 같으면 status에 적고 사용자에게 묻는다.
- 스크립트가 락을 확인할 때는 파일이 있는지만이 아니라 자기 이름 (`codex`, `antigravity`)으로 시작하는지 본다. 남의 락은 "사용 중"이다. (REVIEW R04)
- 서버는 측정이 끝나면 내린다. 띄워 둔 채로 락을 풀지 않는다.
- GPU 작업 중에는 사용자에게 무거운 앱을 닫아 달라고 status에 적는다 (RAM 32GB가 빠듯하다).

## 진행 보고

자기 파일 `docs/status/<agent>.md` (`claude-code.md`, `codex.md`, `antigravity.md`)에만, 최신 항목을 맨 위에 쓴다. Claude 파일 이름이 `claude.md`가 아닌 이유: Windows는 대소문자를 구분하지 않아 Claude Code가 그 파일을 `CLAUDE.md` 지시문으로 읽어 들인다.

```markdown
## 2026-12-20 15:30 X2 DONE | IN PROGRESS | BLOCKED
- 한 일:
- 검증: 실행한 명령과 실제 출력 수치
- 다음 / 막힌 점:
```

완료는 `docs/TASKS.md`의 검증 항목을 실제 산출물로 확인했다는 뜻이다. "돌아갈 것이다"는 완료가 아니다. 게이트(G1~G4) 직전 작업을 끝내면 `READY FOR REVIEW: G<n>`을 적는다.

## 환경

- Windows 11, PowerShell. RTX 5060 Laptop 8GB (Blackwell, sm_120). RAM 32GB. NVIDIA 드라이버 592.01. C: 여유 약 400GB.
- Python 3.12 (`py -3.12`). venv는 분리한다: `.venv-train` (Codex), `.venv-bench` (Antigravity). PolyStrata는 자체 venv를 쓴다.
- WSL Ubuntu 없음. 학습은 네이티브 Windows, 안 되면 Kaggle.
- 경로는 저장소 루트 기준 상대 경로. 설정 파일 안의 경로 구분자는 `/`.
- 문서는 한국어, 코드와 식별자와 로그는 영어.

## 코드 규칙

- 요청된 것만 최소로 만든다. 쓰지 않을 옵션, 추상화, "나중을 위한" 코드 금지.
- 경로와 하이퍼파라미터는 `configs/`와 CLI 인자로 받는다. 절대 경로 하드코딩 금지.
- 다시 실행해도 같은 결과: seed 3407. 이미 있는 산출물을 덮어쓰기 전에 확인한다.
- 외부 입력 (설정 파일, manifest, 서버 응답)은 경계에서 검증하고, 안쪽 코드는 그 결과를 믿는다.
- 분기나 파싱이 있는 로직은 `tests/<area>/`에 작은 테스트 하나.
