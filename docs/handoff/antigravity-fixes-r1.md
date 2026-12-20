# Antigravity 수정 지시 R1

> **12-20 개정: 학습은 Kaggle로 간다.** 사용자는 다른 작업 때문에 앱을 닫을 수 없다.
> - Codex는 로컬 GPU를 쓰지 않는다. 그래서 B0L은 기다리지 않고 바로 돌릴 수 있다.
> - Kaggle 결과는 `merged_gguf: null`이다. 학습본 비교는 llama.cpp B0L↔F2L이 주 경로다.
> - 로컬 GPU 작업은 앱이 열린 상태에서 돈다. B0도 그렇게 끝났다 (가용 RAM 0.49 GiB).
> - 작업마다 시작 직전의 가용 RAM을 status에 적는다. 정확도는 그대로 쓰고, 속도는 "작업 중 측정 (하한)"으로 표기한다.

목표는 두 가지다.
- B0 베이스라인을 공개 저장소에 올릴 수 있는 상태로 정리한다.
- 학습본을 비교할 현실적 경로인 llama.cpp (B0L↔F2L)를 학습이 끝나기 전에 준비한다.

G2는 조건부 통과다. 조건은 아래 P0-2와 P0-3이다.

먼저 읽을 것
- `docs/REVIEW.md`의 R03, R04, R07, R08, R09, R10, R12~R14
- `docs/INTERFACE.md` I6 (이번에 규칙 두 줄을 추가했다)

번호 순서대로 진행한다.

## P0-1. R04: GPU 락 소유자 확인

- **할 일**
  - `serve/common.ps1`의 `Assert-GpuLockPresent`를 고친다. 락 내용이 `antigravity`로 시작하지 않으면 throw한다. 메시지는 "다른 에이전트가 GPU 사용 중"이다.
  - `start_polystrata.ps1`과 `start_llamacpp.ps1`의 `-SkipGpuLockCheck`는 지운다. 점검은 `-DryRun`이 한다.
- **이유**: 지금은 Codex가 학습 중이어도 락 파일이 있으니 서버가 뜬다. 32GB RAM에서 둘이 동시에 돌면 학습이 죽는다.
- **완료 기준**: 임시 폴더를 저장소 루트로 넘겨서 확인한다. 진짜 `.locks/`는 건드리지 않는다.
  - `codex X2 ...` 락이면 throw한다.
  - `antigravity A5 ...` 락이면 통과한다.

## P0-2. R07: 절대 경로 제거

- **할 일**
  - `metrics.json`의 `server_args`를 기록하기 전에 경로를 바꾼다 (I6 새 규칙).
    - `configs/local.env`의 `QWEN4_GGUF_DIR` 값은 `<QWEN4_GGUF_DIR>`로 바꾼다.
    - 저장소 루트 경로는 저장소 기준 상대 경로로 바꾼다.
  - 이미 있는 `results/B0-polystrata-base/metrics.json`을 같은 규칙으로 고친다. 정확도 수치는 바꾸지 않는다.
  - `results/COMPARE.md`를 다시 만든다.
  - `docs/status/antigravity.md`의 모델 경로와 서버 인자도 같은 규칙으로 고친다.
- **완료 기준**: 커밋 대상 파일에 사용자 폴더 경로가 0건이다.
  ```bash
  git ls-files --others --exclude-standard -z | xargs -0 grep -l -i 'Users[\\/]'
  git ls-files -z | xargs -0 grep -l -i 'Users[\\/]'
  ```

## P0-3. R08: 픽스처 결과를 results 밖으로

- **할 일**
  - `results/smoke-polystrata-base/`를 `outputs/smoke/` 아래로 옮긴다. `outputs/`는 git이 무시한다.
  - `bench/eval.py`를 고친다. `--out` 폴더 이름이 `eval_id`와 다르면 거부한다. `--limit`을 쓴 실행이 `results/` 아래에 쓰려 하면 거부한다.
  - 각각 테스트를 하나씩 추가한다.
  - `results/COMPARE.md`를 다시 만든다.
- **완료 기준**
  - COMPARE.md 1절에 B0가 한 줄이다.
  - 다중 `eval_sha256` 경고가 사라진다.
  - `tests/bench`가 모두 통과한다.

## P1-4. R03: llama.cpp 준비

- **CPU 작업 (지금)**
  - Qwen4를 지원하는 llama.cpp Windows CUDA 빌드를 `third_party/llama.cpp`에 받는다. 지원은 ggml-org/llama.cpp PR #33626 이후다. 바이너리는 허용 목록에 있다.
  - RTX 50 (sm_120)이 되는 CUDA 12.8+ 또는 13 빌드를 고른다.
  - 빌드 번호와 `llama-server --version` 출력을 status에 적는다.
  - `start_llamacpp.ps1 -DryRun`으로 인자를 확인한다.
- **GPU 작업 (P0을 끝내는 대로)**: B0L 385행을 돌린다.
  - 학습이 Kaggle로 갔으므로 로컬 GPU를 두고 경쟁하지 않는다. 그래도 락은 잡는다.
  - 앱이 열린 상태라 메모리가 부족할 수 있다. 그 경우 `-NCpuMoe`와 mmap 기본값으로 버틴다. 그래도 실패하면 오류와 가용 RAM을 적고 멈춘다.
  - 요청은 B0와 같다 (I5).
  - 8GB에서는 `-NCpuMoe`가 필요할 수 있다. 값과 이유를 기록한다.
  - 서버 로그에서 아키텍처 인식 줄을 status에 옮긴다.
  - llama-server가 GGUF 내장 템플릿과 `chat_template_kwargs`를 실제로 적용하는지 확인한다 (빌드에 따라 `--jinja`가 필요할 수 있다). 근거는 두 가지다. P1-5의 토큰 수가 맞는지, 그리고 응답에 `<think>`가 없는지.
- **완료 기준**
  - `results/B0L-llamacpp-base/`가 있다.
  - n=385이고 `eval_sha256`이 B0와 같다.
  - 서버를 내리고 락을 풀었다.

## P1-5. R10: 프롬프트 토큰 수

- **할 일**: B0L 서버 (또는 PolyStrata 서버)에 `eval-00000`~`eval-00004`를 I5 요청으로 보낸다. 응답의 `usage.prompt_tokens`를 status에 적는다.
- **완료 기준**: Codex가 같은 5행의 `len(P)`를 적으면, Claude가 대조한다. 엔진마다 따로 적는다.

## P1-6. R09: 측정 조건

- B0 속도 재측정은 사용자가 "앱을 닫았다"고 알려 줄 때만 한다. 그 전까지 COMPARE.md의 속도는 "작업 중 측정 (하한)"으로 표기한다.
- 모든 GPU 작업 직전의 가용 RAM을 status에 적는다.
- B0L과 F2L은 비슷한 조건에서 연달아 돌린다.
- RAM 상태가 `--cold-q2-lut` 경로의 예측을 바꾸는지 확인한다.
  - PolyStrata를 다시 띄울 일이 생기면, B0 앞 20행을 `outputs/` 아래에 다시 평가한다.
  - 예측이 기존 `predictions.jsonl`과 같은지 비교한다.

## P2-7. R12, R13, R14: 정리

- **R12**
  - `.venv-bench`에 jsonschema를 설치하고 `bench/requirements.txt`에 적는다.
  - `bench/manifest.py`의 손 검증 사본 (95-210행)을 지우고, 스키마 파일 하나로만 검증한다.
  - 테스트를 고친다.
- **R13**: `read_local_env`를 `utf-8-sig`로 읽는다.
- **R14**: `serve/README.md`에 평가와 비교 명령을 넣는다. 대상은 B0, B0L, F2L, `bench.compare`다.

## 하지 말 것

- 남의 락을 우회하지 않는다.
- `0.0.0.0`에 바인딩하지 않는다.
- 모델을 받지 않는다.
- `train/`을 고치지 않는다.
- push하지 않는다.

## 보고

`docs/status/antigravity.md`에 기존 형식으로 쓰고, 항목 앞에 R 번호를 붙인다 (예: `R04 DONE`).
