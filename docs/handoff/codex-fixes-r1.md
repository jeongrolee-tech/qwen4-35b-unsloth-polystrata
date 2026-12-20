# Codex 수정 지시 R1 (12-20 개정: 학습은 Kaggle)

사용자는 다른 작업을 하고 있어 앱을 닫을 수 없다. 앱이 열린 상태로는 로컬 학습이 RAM 보호 기준에 걸린다 (지난 1 step 진단, REVIEW R01). 그래서 학습은 Kaggle T4 x2에서 한다. 로컬 GPU는 Antigravity의 평가에만 쓴다.

목표는 Kaggle에서 5 step 스모크 → G1 → 본 학습을 마치는 것이다. 마지막에 run 폴더를 로컬 `artifacts/runs/`로 가져와 `--verify-run`을 통과시킨다.

먼저 읽을 것
- `docs/REVIEW.md`의 R02, R06, R10, R11
- `AGENTS.md`
- `docs/TASKS.md` X2K

번호 순서대로 진행한다. 로컬에서는 CPU 작업만 한다. **12-20 21:00 개정: P0-4 다음은 [night-run.md](night-run.md)다. P0-5 (Kaggle)는 보류.**

## P0-1. R02: T4에서 bf16 오판정

- **할 일**: `train/train.py:90`의 `bf16 = torch.cuda.is_bf16_supported()`를 Unsloth의 판정으로 바꾼다 (`from unsloth import is_bfloat16_supported`).
- **이유**
  - torch는 에뮬레이션을 포함하는 것이 기본값이다. 그래서 T4 (compute 7.5)에서 True를 낼 수 있다 (`torch/cuda/__init__.py`의 `is_bf16_supported` 마지막 분기).
  - Unsloth는 capability ≥ 8로 판정한다 (`unsloth/models/_utils.py:5359`).
  - 그대로 두면 Kaggle에서 bf16으로 시작한다. 그러면 실패하거나 아주 느리고, fp16 + `UNSLOTH_FP16_INIT_SCALE=8192` 경로를 타지 않는다.
- **완료 기준**
  - 모의 테스트를 하나 추가한다. Unsloth 판정이 False일 때 TrainingArguments가 `fp16=True, bf16=False`를 받는지 본다.
  - `tests/train`이 모두 통과한다.

## P0-2. R06: Kaggle 노트북을 주 경로로 완성

- **모델**
  - Kaggle 안에서 Hub로 두 샤드를 받는다 (TASKS X2K가 허용, 로컬 중복 다운로드 아님).
  - 받은 뒤 shard1 크기가 `24719106144`인지 확인한다. 다르면 멈춘다.
  - `train.py`는 지금처럼 `HF_HUB_OFFLINE=1`로 받은 폴더를 읽는다.
- **디스크**
  - 받기 전에 `df -h`를 출력한다.
  - 36GB가 들어가는 위치에 받는다. 공식 Unsloth Kaggle 노트북이 쓰는 위치를 따른다.
- **설치**: `pip install -U -r train/requirements.txt` 대신 공식 Unsloth Kaggle 노트북의 설치 셀을 따른다. Kaggle에 설치된 CUDA용 torch를 바꾸지 않기 위해서다.
- **자리표시자**: `expected_size`와 데이터 해시 3개를 채운다 (status 14:16 기록값).
- **업로드 입력**: `train/`, `contracts/`, `configs/train.yaml`, `data/processed/`만 비공개 데이터셋 하나로 올린다. 약 4 MB다.
- **스모크 셀**
  - 5 step이 끝나면 어댑터 GGUF 저장을 시험한다 (R11). 호출은 `save_pretrained_gguf(save_method="lora", quantization_method="q8_0")`이다.
  - 스모크 run 폴더의 `adapter_gguf/`에 저장하고, manifest는 쓰지 않는다.
  - 걸린 시간과 크기를 출력한다.
- **결과 출력**: TASKS X2의 결과 항목을 노트북 출력에 모두 찍는다. 사용자가 출력만 붙여 넣어도 G1 판정이 되게 한다.
  - 로드 시간
  - s/step (첫 step 제외)
  - 최대 VRAM: GPU 두 장 각각, 그리고 `max_memory_allocated`
  - 최대 RAM
  - step별 loss
  - `sample.txt` 전문
  - 설치된 버전 5개
- **가져오기**
  - 본 학습 셀은 끝나면 run 폴더 하나만 zip으로 묶는다. 내용은 `adapter/`, `adapter_gguf/`, `train_log.jsonl`, `summary.json`, `manifest.json`이다.
  - 사용자가 그 zip을 내려받아 로컬 `artifacts/runs/<run_id>/`에 풀면 된다.
- **사용자 안내**: 노트북 첫 마크다운 셀에 사용자가 할 일을 번호 순서로 적는다.
  1. 계정 준비 (GPU와 인터넷을 쓰려면 전화 인증이 필요할 수 있다).
  2. 데이터셋을 만들고 노트북에 연결한다.
  3. 가속기 GPU T4 x2를 고르고 인터넷을 켠다.
  4. 정해진 셀을 실행한다 (스모크 → G1 판정 뒤 본 학습).
  5. 결과 zip을 내려받는다.
- **완료 기준**
  - 노트북 JSON이 유효하고, 코드 셀이 compile된다.
  - 로컬에서 같은 경로 계산으로 파일 검사 셀의 논리를 한 번 시험한다. Kaggle 경로는 임시 폴더로 흉내 낸다.

## P0-3. R10: 프롬프트 토큰 수

- **할 일**: `eval-00000`~`eval-00004` 5행 각각에 대해 `len(P)`를 status에 적는다. P는 `add_generation_prompt=True, enable_thinking=False`로 렌더링한 생성 프롬프트다. 지난번에 쓴 GGUF 토크나이저 경로를 쓴다.
- **완료 기준**: Antigravity가 같은 5행의 서버 `usage.prompt_tokens`를 적으면, Claude가 두 수를 대조한다.

## P1-4. G1 이후

1. 사용자가 스모크 출력을 가져오면, status에 TASKS X2 형식으로 옮긴다. 그리고 `READY FOR REVIEW: G1`을 적는다.
2. G1에서 `max_steps`가 정해지면, 사용자가 본 학습 셀을 실행한다.
3. zip을 로컬에 풀면 `.venv-train/Scripts/python.exe -B train/train.py --verify-run <run_id>`를 돌린다.
4. 통과하면 `READY FOR REVIEW: G3`를 적는다.

## 보류 (사용자가 PC를 비울 수 있을 때만)

- **R05**: Windows Triton 우회를 추적되는 코드로 옮긴다. 로컬 학습을 다시 시도할 때만 필요하다.
- **R11 병합**: `"ud-q4_k_xl"` 이름 확인과 로컬 병합. Kaggle 결과는 `merged_gguf: null`이다. 그래서 비교는 llama.cpp F2L로 한다.

## P0-4. R16: 토크나이저 일치 검사

12-20 20:15 추가. Kaggle 스모크 전에 끝낸다.

- **할 일**
  - `train/train.py`에서 토크나이저를 받은 직후에 두 가지를 검사한다. 스모크와 본 학습 모두 적용한다.
    - `tokenizer.encode("activate_my_card", add_special_tokens=False)`의 길이가 3이다.
    - eval-00000의 len(P)가 458이다. 렌더링은 `inputs.encode`와 같다.
  - 하나라도 다르면 학습 전에 멈춘다. 두 값은 G1 REPORT에도 출력한다.
  - status의 R10 표를 REVIEW R16의 값으로 고치고, 어떤 경로로 쟀는지 한 줄 적는다.
  - 코드가 바뀌었으니 입력 ZIP을 다시 만들고 새 SHA-256을 status에 적는다.
- **이유**
  - status의 619는 Unsloth의 qwen4 pre-tokenizer 보정이 빠진 경로로 잰 값이다. 실제 학습 경로 (`gguf_packed=True`)는 458로, llama.cpp 서버의 값과 같다 (REVIEW R16, 실측).
  - 이 일치는 Unsloth가 덧붙이는 보정에 달려 있다. Kaggle 환경에서 보정이 빠지면 학습은 오류 없이 서버와 다른 토큰열로 진행된다. 검사가 있으면 G1에서 바로 드러난다.
- **완료 기준**: 모의 테스트에서 토큰 수가 다르면 멈추는지 확인한다.

## P0-5. Kaggle 실행을 CLI로

12-20 20:40 추가. 사용자가 브라우저 작업을 하지 않도록, P0-4가 끝나면 Codex가 Kaggle을 직접 돌린다.

> **12-20 21:00 보류.** 오늘 밤 로컬 실행 ([night-run.md](night-run.md))이 우선이다. 밤 실행이 실패하면 그때 진행한다.

- **시작 조건**: 사용자가 `%USERPROFILE%\.kaggle\kaggle.json`을 두었다고 알려 준 뒤 시작한다.
- **할 일**
  1. kaggle CLI를 설치한다. `kaggle config view`로 인증을 확인한다.
  2. 입력 ZIP을 비공개 Dataset으로 올린다 (`kaggle datasets create`, 이미 있으면 `version`).
  3. 노트북을 비공개 커널로 push한다. GPU와 인터넷을 켜고, 2번 Dataset을 붙인다.
     - 가속기는 T4 x2여야 한다. `kaggle kernels push --help`에서 가속기 옵션과 값을 확인한다. 기본값 (P100 한 장)으로 돌리지 않는다.
     - 노트북은 스모크 (①~④)까지만 실행되어야 한다. 본 학습 (⑤)은 G1 승인 전에 꺼져 있다.
  4. `kaggle kernels status`로 끝날 때까지 기다린다. `kaggle kernels output`으로 결과를 `artifacts/runs/` 아래로 받는다.
  5. G1 REPORT를 status에 TASKS X2 형식으로 옮기고 `READY FOR REVIEW: G1`을 적는다.
- **지킬 것**
  - 토큰 파일을 읽어서 출력하거나, 저장소에 복사하거나, 로그에 남기지 않는다.
  - Kaggle 사용자 이름이 들어가는 `kernel-metadata.json`은 커밋하지 않는다 (`.gitignore` 처리됨).
  - Dataset과 커널은 비공개로 만든다.
  - 네트워크가 막혀 있으면 우회하지 않는다. status에 `BLOCKED: kaggle network`로 적고 멈춘다.
- **완료 기준**: 커널 상태가 complete이고, 받은 출력에 G1 REPORT (s/step, loss, 피크 메모리, R16 토큰 검사, 어댑터 GGUF 저장 결과)가 있다.

## 하지 말 것

- 로컬에서 1 step, 스모크, 본 학습을 돌리지 않는다. 사용자가 PC를 쓰는 중이다.
- 보호 기준을 낮추지 않는다.
- 16-bit 병합을 하지 않는다.
- 로컬에서 모델을 받지 않는다.
- Kaggle 토큰이나 키를 파일에 쓰지 않는다.
- `train/`, `notebooks/` 밖의 파일을 고치지 않는다 (`docs/status/codex.md`는 예외).
- push하지 않는다.

## 보고

`docs/status/codex.md`에 기존 형식으로 쓰고, 항목 앞에 R 번호를 붙인다 (예: `R02 DONE`).
