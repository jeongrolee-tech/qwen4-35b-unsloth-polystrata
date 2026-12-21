# Codex status

## 2026-12-21 03:06 G3 통과 · R20 재현 확인 · R23 Git 쓰기 차단

- **재현 명령** · 저장소 루트에서 `.\.venv-train\Scripts\python.exe -B train/export_only.py 20261221-0034-night-09842198`. [CPU 복구 코드](../../train/export_only.py)는 llama.cpp `165d8a2fe`와 로컬 GGUF 헤더, PEFT 어댑터, 학습 로그를 사용한다. 기존 복구 스크립트나 임시 config에 의존하지 않는다.
- **재실행 결과** · 임시 폴더에서 새로 만든 35,096,928 bytes, 200개 텐서의 SHA-256은 `ae9c375dfa07a6e7d4898ccf2231f71795b1cb6f956c8f279271c5b61da7a4c7`로 기존 GGUF와 일치했다. 기존 발행 시각을 보존해 manifest 전체를 비교했다. 출력은 `GGUF and manifest match, no changes`, `Verified 20261221-0034-night-09842198`. 원본 manifest SHA-256도 실행 전후 `166471b9a08d57b3789f9d14183776280ef21ea8cad8b6a43cac2930baa48fa7`로 동일했다. 기존 파일은 덮어쓰지 않는다.
- **야간 실행** · [워커](../../train/night_worker.py)가 Unsloth import 전에 소스와 커밋을 확인하고 `UNSLOTH_LLAMA_CPP_PATH`를 `third_party/llama.cpp-src`의 절대 경로로, `UNSLOTH_AUTO_INSTALL=0`으로 설정한다. 소스가 없으면 설치 전에 중단한다. DryRun `20261221-0305-night-45572965-dry` EXIT=0, 두 자식의 경로 및 자동 설치 비활성 로그와 락 해제를 확인했다.
- **CPU 테스트** · `tests/train` 9개와 `train` 11개 통과. [병합 회귀 테스트](../../train/test_export_only.py)는 rank 32의 ΔW가 두 rank 16 ΔW를 세로로 붙인 값과 일치하는지 검사한다. 이번 작업에서 GPU·재학습·시스템 설치는 사용하지 않았다. Claude의 G3 통과 및 F2L 299/385(77.66%), 형식 100% 확인을 인계받았다.
- **R23** · 자기 경로만 지정한 `git add -N`이 `.git/index.lock: Permission denied`로 실패했다. 이 세션에서는 Git 등록과 커밋이 불가능해 새 소스가 아직 미추적 상태다. push 없음.

## 2026-12-21 02:53 X3·X4 DONE · READY FOR REVIEW: G3

- **최종 GGUF** · [artifacts/runs/20261221-0034-night-09842198/adapter_gguf/adapter-q8_0.gguf](../../artifacts/runs/20261221-0034-night-09842198/adapter_gguf/adapter-q8_0.gguf) · **35,096,928 bytes, 200개 텐서**(100쌍). SHA-256 `ae9c375dfa07a6e7d4898ccf2231f71795b1cb6f956c8f279271c5b61da7a4c7`.
- **실측** · 로컬 스모크 5 step, R16 3/458, 평균 132.35초로 G1 통과. 본 학습 60 step, 첫 step 제외 평균 55.568559초, 학습 3,443.765초. 마지막 loss 0.0983004, eval loss 0.5624607 → 0.2172661. 야간 전체 가용 RAM 최저 537 MiB, 최대 VRAM 5,210 MiB. 본 학습 40층 중 GPU 3층, RAM 12층, 디스크 25층.
- **복구** · 기존 내보내기에서 winget 호출이 실패했다. 재학습·GPU·시스템 설치·가중치 다운로드 없이 `HF_HUB_OFFLINE=1`로 복구했다. llama.cpp `165d8a2fe`에 GGUF 메타데이터로 복원한 config만 전달했다. 일반 Linear LoRA의 r=alpha=16, 패턴 없음, rsLoRA 비활성으로 초기 배율 보정은 1이다.
- **호환성** · 원본 GGUF 30개 층의 `attn_qkv_gate`에 맞춰 Unsloth 후처리로 분리된 60쌍을 30쌍으로 합쳤다. 합친 층은 rank 32, B 배율 2로 원래 효과를 보존한다. 전체 이름·차원, 유한값과 합친 B의 배율을 확인했다. `--outtype q8_0`에서 A 100개는 Q8_0, 원래 행 너비가 16인 B는 변환기에서 F16으로 처리되어 후처리 후에도 100개 모두 F16이다.
- **검증** · [manifest.json](../../artifacts/runs/20261221-0034-night-09842198/manifest.json)은 기존 `publish()`로 발행했다. `train/train.py --verify-run 20261221-0034-night-09842198` 및 `python -m bench.manifest --run-dir artifacts/runs/20261221-0034-night-09842198 --json` 통과. 야간 지침에 따라 베이스 병합 없이 `merged_gguf=null`. [export_only.log](../../artifacts/runs/20261221-0034-night-09842198/export_only.log)에 복구 과정을 기록했고 원래 실패 기록인 `night_summary.json`은 SHA-256 불변이다. G3 승인 후 F2L에서 실제 서버 로딩과 385행 정확도를 확인한다.

## 2026-12-21 00:31 READY: night-run

- **P0-4 재확인** · R16은 스모크와 본 학습에서 LoRA 생성 전에 3/458을 검사한다. 아래 R10 정정과 입력 ZIP SHA-256 `d7e21e21a845d18725565b67318f9ede343b7d8dac2d25b4d0e11d86fbb7394a`를 확인했다. 야간 전용 파일은 ZIP에 포함되지 않는다. P0-5는 보류한다.
- **야간 실행** · [run_night.ps1](../../train/run_night.ps1)이 [night.py](../../train/night.py)를 호출한다. 실전 시작 전 무거운 앱을 닫아 가용 RAM 16 GiB 이상을 확보해야 한다. 전체 6시간 제한과 RAM 512 MiB, 커밋 여유 4 GiB, 디스크 여유 8 GiB 보호 기준을 적용한다. 스모크와 본 학습은 한 락 아래 별도 프로세스에서 시작한다.
- **00:33 Claude 리뷰 반영** · 모델 재로딩과 학습 전후 평가 시간을 고려해 두 시간 검사를 `NIGHT_LIMIT_HOURS = 6`으로 통일했다. G1은 180초/step, 60~300 step 유지. CPU 19개 통과(21,599초 허용, 21,600초 중단), `20261221-0033-night-30403385-dry` DryRun EXIT=0, 락 해제 확인.
- **G1** · 5개 유한 loss와 R16 통과 후 2~5번째 step 평균이 180초 이하여야 한다. 본 학습은 `clamp(floor(5400 / s_per_step), 60, 300)` step으로 진행한다. q8_0 어댑터와 `merged_gguf: null`을 확인하고 `--verify-run` 실패 시 manifest를 격리한다.
- **R05** · [night_worker.py](../../train/night_worker.py)에서 Triton 상대 캐시와 자식별 임시 폴더를 설정한다. 기존 `.venv-train/probe_local.py` 의존성을 제거했다. 새 파일은 Git 무시 대상에서 제외되어 있으나 이 세션의 `.git/index.lock` 쓰기 권한이 없어 `git add -N`은 실패했다. Git 등록은 남아 있다.
- **검증** · CPU 단위 테스트 `tests/train` 9개, `train` 10개 통과. RAM 부족, 다른 소유자의 락 보존, 511 MiB 보호 중단, 시간 초과, G1 경계와 검증 실패 격리를 포함한다. 두 DryRun 모두 `night.log`와 `night_summary.json` 생성, `lock_released=true`, manifest 없음. 실패 뒤 다음 PowerShell 명령 실행도 확인했다.
- **실측 범위** · 시작 RAM과 락, 자식 프로세스 임시 폴더 생성은 실제 확인했다. 아래 토큰 수와 학습 지표, 내보내기 및 검증은 모의 값이다. GPU와 Triton 컴파일, 실제 G1, 어댑터 및 평가 결과는 미확인이다. Antigravity도 00:28 준비 완료를 기록했다.

```text
PS> .\train\run_night.ps1 -DryRun
20261221-0030-night-51901208-dry | available RAM=19549 MiB
DRY RUN | simulated RAM gate=20 GiB, training and verify | no GPU
R16 3/458 | smoke 5 finite losses
G1 30.00 s/step | max_steps=180
Full + q8_0 adapter | merged_gguf=null
--verify-run OK (simulated)
GPU lock released
OK artifacts/runs/20261221-0030-night-51901208-dry/night_summary.json
EXIT=0

PS> .\train\run_night.ps1 -DryRun -SimulateFailure
20261221-0030-night-52128795-dry | available RAM=19540 MiB
DRY RUN | simulated RAM gate=20 GiB, training and verify | no GPU
R16 3/458 | smoke 5 finite losses
GPU lock released
STOP ValueError: G1 speed failed: 181 s/step
FAIL artifacts/runs/20261221-0030-night-52128795-dry/night_summary.json
EXIT=1
```

## 2026-12-20 20:51 R16 DONE · R10 정정 · Kaggle G1 실측 대기

- **새 입력 ZIP** · [b77-input.zip](../../notebooks/b77-input.zip) 106,221 bytes, 압축 전 3,397,208 bytes, 15개 파일. SHA-256 `d7e21e21a845d18725565b67318f9ede343b7d8dac2d25b4d0e11d86fbb7394a`. 기존 Dataset을 교체하고 [수정된 노트북](../../notebooks/kaggle_train.ipynb)을 새 세션에서 사용한다.
- **중단 조건** · 스모크와 본 학습 모두 토크나이저를 받자마자 LoRA 구성 전에 검사한다. `activate_my_card`가 3토큰이고 `eval-00000` 생성 프롬프트가 458토큰이어야 통과한다. 두 실측값은 `summary.json` 및 G1 REPORT의 `tokenizer_counts`에 남긴다. 보고서 검사도 두 값이 없거나 다르면 실패한다.
- **CPU 검증** · 기존 테스트 9개와 train/ 테스트 3개 통과. 스모크와 본 학습 각각 라벨만 불일치, 프롬프트만 불일치, 둘 다 불일치인 6개 모의 사례에서 LoRA와 Trainer 호출 전 중단을 확인했다. 노트북 코드 5셀 compile 통과. ZIP 전 파일 원본 일치, 임시 Kaggle 경로에서 입력 검사와 데이터 해시 3개 일치 확인.
- **측정 정정** · 기존 619는 Qwen4 분할 보정이 누락된 값이다. 아래 R10 표를 REVIEW R16 기준으로 정정했다. GGUF 메타데이터와 설치된 Unsloth의 Qwen4 분할 규칙을 Transformers 5.18.0에서 CPU로 재현해 보정 전 5/619 거부, 보정 후 3/458 통과를 확인했다. 같은 경로로 정답과 EOS까지 포함한 입력 길이는 학습 452~512, 평가 451~502토큰이다. 이전 보정 없는 길이 측정값을 대체한다. 정식 상한 1,024 유지.
- 로컬 GPU와 학습은 실행하지 않았다. Kaggle에서 실제 로더가 반환한 토크나이저의 두 값은 ④ 실행 후 확인한다.

## 2026-12-20 19:14 R02 DONE · R06 노트북 준비 완료 · R10 학습 측 DONE · R11 실측 대기

- **R02** · Unsloth의 `is_bfloat16_supported()`로 정밀도를 판정한다. T4용 FP16 초기 스케일은 import 전 8192로 설정한다. Torch가 True, Unsloth가 False인 모의 환경에서 TrainingArguments의 fp16=True, bf16=False, max_steps=5를 확인했다. R1의 쓰기 범위에 맞춰 새 테스트는 `train/test_kaggle.py`에 뒀다.
- **R06** · 초기 입력 ZIP은 R16 수정본으로 교체했다. 현재 파일과 SHA-256은 상단 R16 참조.
- **R06 검증** · `python -B -m unittest discover -s tests/train` 9개, `python -B -m unittest discover -s train -v` 2개 통과. 노트북 JSON 파싱 및 코드 셀 5개 compile 통과. 임시 input/datasets/user/b77에서 실제 ZIP을 풀어 ①의 stage 실행, 해시 3개 일치 및 eval 385행 확인. 변조 파일 거부, 모의 G1 출력과 단일 run ZIP 범위 검사 통과.
- **R06 실행** · [공식 예제](https://github.com/unslothai/notebooks/blob/main/nb/Kaggle-Qwen4_%2835B_A3B%29-GGUF_Conversational_Q4_K_XL.ipynb)에 맞춰 설치 시 Kaggle의 Torch와 Torchvision 버전을 유지한다. ③은 df 및 Hub 캐시 공간 확인 후 Kaggle에서만 동일 리비전 두 샤드를 받는다. 크기 24,719,106,144 / 11,520,258,240 bytes 확인 후 자식 학습 프로세스는 HF_HUB_OFFLINE=1로 실행한다.
- **R10 정정** · [REVIEW R16](../REVIEW.md#r16)의 Unsloth `gguf_packed._extra_gguf_config_archs()` 안에서 `AutoTokenizer`를 사용한 측정값이다. `add_generation_prompt=True, enable_thinking=False`로 렌더링한 P의 길이이며 정답과 EOS는 제외했다. 첫 행은 llama.cpp B0L 로그의 458과 일치한다.

| id | len(P) |
|---|---:|
| eval-00000 | 458 |
| eval-00001 | 451 |
| eval-00002 | 455 |
| eval-00003 | 456 |
| eval-00004 | 456 |

- **R11** · Kaggle 스모크의 5 step 직후 q8_0 LoRA GGUF 내보내기를 호출하고 시간·크기를 기록한다. 스모크는 manifest를 발행하지 않는다. 변환 호출과 파일 검사는 모의 테스트만 통과했다. 실제 llama.cpp 변환과 두 GPU의 피크 측정은 Kaggle 실행을 기다린다.
- **다음** · 사용자가 Kaggle T4 × 2에서 ①~④ 실행 후 G1 REPORT를 전달한다. G1 승인 전 ⑤는 비활성이다. 본 학습 ZIP은 adapter/, adapter_gguf/, train_log.jsonl, summary.json, manifest.json만 담고 merged_gguf=null이다. 로컬 반입 후 --verify-run으로 G3 확인 예정. 이번 작업에서 로컬 GPU 실행, 모델 다운로드, 외부 업로드, 본 학습은 모두 하지 않았다.

## 2026-12-20 14:46 X0 DONE · X1 DONE · X2 안전 중단

- **Antigravity A3 준비 완료**. 385행 B0용 파일과 해시는 아래 14:16 기록 참조. GPU 락 해제 확인. 실행 전 현재 메모리 여유를 다시 확인해야 한다.
- PyPI 공식 wheel과 로컬 캐시로 프로젝트 가상환경에 47개 패키지를 오프라인 설치했다. `uv pip install --python .venv-train --no-index --find-links .venv-train --link-mode copy -r train/requirements.txt` 실행 후 `pip check` 통과. `pip freeze` 결과 unsloth 2026.12.13, unsloth_zoo 2026.12.10, transformers 5.18.0, torch 2.14.1+cu130, gguf 0.19.0. `import unsloth, torch` 후 NVIDIA GeForce RTX 5060 Laptop GPU True. 단위 테스트 9개 통과.
- Unsloth가 xformers 로딩에 실패해 PyTorch attention으로 전환했다. Triton은 한글 절대 캐시 경로에서 디코딩 오류가 났고 기본 임시 디렉터리에 빌드 권한이 없었다. 상대 캐시 경로와 가상환경 내부의 프로세스 전용 임시 폴더를 사용해 CUDA arch=120을 확인했다. 이 환경용 실행 래퍼는 Git 제외된 `.venv-train/probe_local.py`다.
- `HF_HUB_OFFLINE=1`에서 `.venv-train/Scripts/python -B .venv-train/probe_local.py --one-step` 실행. `artifacts/runs/20261220-1445-23-one-r4/resources.jsonl` 51회 측정. 27.484초 후 가용 RAM 1,831 → 269 MiB로 512 MiB 중단 기준 도달. 시스템 RAM 최대 31,920 MiB, VRAM 관측 최대 204 MiB, 커밋 잔여 27,865 MiB, 전체 디스크 읽기 1,132.59 MiB / 쓰기 227.36 MiB. 중단 후 RAM 여유 2.68 GiB, VRAM 사용 0 MiB.
- 0/1 step. 전체 가중치 로딩과 SSD 자동 오프로딩 진입 여부는 확인되지 않았다. CUDA OOM이나 실제 학습 시간으로 해석할 수 없다. 보호 기준을 낮추지 않고 로컬 재시도 중단. 현재 앱을 계속 사용해야 한다면 동일 quant의 Kaggle T4 × 2 대안을 권장한다. G1 미완료, 본 학습 및 X4 미실행.

## 2026-12-20 14:16 X1 DONE · A3 입력 준비 완료 · X0 BLOCKED

- 추가 검사에서 Transformers 5.27.0으로 첫 GGUF 샤드의 토크나이저를 복원한 뒤 `inputs.encode`를 전체 데이터에 실행했다. 정답과 EOS 포함 학습 614~674토큰, 평가 614~665토큰. 1,585건 모두 1,024토큰 이내로 마스킹 검사를 통과했다. Unsloth 로더 자체는 미검증이다.

- Antigravity는 `data/processed/eval.jsonl`과 `data/processed/labels.json`으로 B0 정식 평가를 시작할 수 있다. GPU 락 없음. B0 결과와 아래 eval_sha256을 대조한 뒤 G2를 요청한다.
- [PolyAI 원본](https://github.com/PolyAI-LDN/task-specific-datasets/tree/master/banking_data) train.csv 839,073 bytes, test.csv 239,961 bytes를 브라우저로 저장했다. 두 SHA-256 모두 [공식 메타데이터](https://huggingface.co/datasets/PolyAI/banking77/raw/main/dataset_infos.json)와 일치했다. CC BY 4.0, seed 3407로 표본 추출 후 I2/I3 채팅 포맷으로 변환했다.
- `.venv-train/Scripts/python -B train/prepare_data.py --csv-dir .venv-train/banking77` 두 번 실행해 세 파일의 바이트 및 해시 일치 확인. `train/train.py` 입력 검사 통과. train 1,200행, eval 385행, 각각 ID 유일, 77라벨 모두 포함, 평가 라벨당 5행, 두 split 간 동일 질문 0개. 단위 테스트 9개 통과. 아래 해시는 실제 데이터 기준이다.
- eval.jsonl SHA-256 `68aec19c559cd6aaa2ee76f8669b5d85444cf6413728e48325f980e118bd6ed9`
- labels.json SHA-256 `76cb8a31661ad76df3c9237f82fa2879748ef275f8dccce5a82c5ec124b96bcd`
- train.jsonl SHA-256 `7486cb9cf89cfc79a40e313b80cf44d14a68ebeb61e9a7ce29df3678278edb42`
- X0은 Python 패키지 설치 경로에서 PyPI 접근이 차단돼 있다. X2 실학습 검증 및 G1 미완료. 이번 데이터 준비에 GPU를 사용하지 않았다.

## 2026-12-20 13:56 개발 기록 DONE · X0~X2 BLOCKED

- [Codex 학습 개발 기록](../../train/CODEX_LOG.md)에 주요 이슈, 설정 변경 근거, 검증 범위와 남은 완료 기준을 정리했다.
- 가상환경에서 `python -B -m unittest discover -s tests/train` 9개 통과(0.272초). PyPI 연결 거부와 패키지 3개 미설치 재확인. 실제 학습 0 step.

## 2026-12-20 01:59 X2 BLOCKED

- 기존 5 step과 분리한 Windows 로컬 진단이다. [Unsloth GGUF](https://unsloth.ai/docs/get-started/fine-tuning-llms-guide/gguf-training)와 [Qwen4](https://unsloth.ai/docs/models/qwen4/train) 문서에 따라 packed GGUF, offload_layers="auto"로 VRAM → RAM → SSD 및 engram 자동 오프로딩을 사용하도록 설정했다. 문서에서 별도 SSD 강제 비율이나 VRAM 예약 인자는 확인되지 않아 추가하지 않았다. 실제 자동 배치와 VRAM 여유는 미검증이다.
- Windows GetPerformanceInfo 및 EnumPageFilesW 조회 결과 물리 RAM 31.43 GiB, 커밋 69.51/103.43 GiB, C: 페이지 파일 72 GiB 중 8.99 GiB 사용, 피크 11.85 GiB. NVMe 드라이브 여유 약 398 GiB. 커밋 여유는 사용 가능한 물리 RAM과 다르다. SSD의 GGUF 읽기와 OS 페이징이 겹치면 응답이 크게 느려질 수 있다. Windows 설정 변경 없음.
- `--one-step`은 q/k/v/o_proj만, r=alpha=4, gradient checkpointing="unsloth", batch=1, accumulation=1, 길이 상한 512, max_steps=1이다. 첫 업데이트의 학습률이 0이 되지 않도록 진단에서만 warmup=0으로 뒀다. Transformers 5.27.0의 GGUF 토크나이저 변환기로 첫 샤드 메타데이터를 직접 읽어 검사했다. 기존 77라벨 샘플은 EOS까지 621토큰이다. 진단에만 앞 60라벨을 사용해 493토큰(마스킹 487, 정답과 EOS 6)을 확인했다. I2/I3 정식 데이터와 기본 설정은 유지했다.
- `.venv-train/Scripts/python -B train/train.py --one-step` 실행 결과 run `20261220-0158-40-one-r4`에서 ModuleNotFoundError: unsloth. 0.25초 동안 GPU 사용량 관측 0 MiB, 최소 가용 RAM 3821 MiB, 시스템 디스크 읽기 64 KiB, 쓰기 0. 가중치 로딩 전 종료, 완료 0 step. loss와 s/step 미측정. PyPI 연결이 계속 거부되며 unsloth, unsloth_zoo, gguf 설치 필요. 이는 OOM 판정이 아니다.
- `.venv-train/Scripts/python -B train/train.py --io-probe`로 두 샤드에서 각각 64 MiB를 8 MiB씩 GPU에 복사하고 각 마지막 블록을 대조했다. 첫 run `20261220-0157-25-io`에서 62/47 ms, 시스템 VRAM 관측 피크 122 MiB, torch 최대 할당 8 MiB, RAM 최대 28611 MiB, 최소 가용 3578 MiB, 전체 디스크 읽기/쓰기 424.46/33.46 MiB. 재실행 `20261220-0158-48-io`에서는 15/15 ms, RAM 최대 29042 MiB, 최소 가용 3146 MiB, 최소 커밋 여유 33038 MiB, 전체 디스크 읽기/쓰기 2.21/0.92 MiB. 파일 캐시와 다른 프로세스 영향이 포함되며 학습 속도나 실제 오프로딩 측정값으로 쓸 수 없다.
- 부모 프로세스가 약 0.5초 간격으로 resources.jsonl에 기록한다. 진단용 중단 기준은 가용 RAM 512 MiB 미만, 커밋 여유 4 GiB 미만, 모델 볼륨 여유 8 GiB 미만 또는 900초 초과다. 급격한 메모리 사용 증가를 완전히 방지할 수 없다. GPU 락 해제 확인. `python -B -m unittest discover -s tests/train -v` 9개 통과. 다음은 패키지 설치 후 --one-step 재실행이며 정규 G1 판정 대상은 아니다.

## 2026-12-20 01:50 X0~X2 BLOCKED

- 모델 경로 문제 해소. 사용자 요청으로 `configs/local.env`를 예시에서 생성하고 지정한 로컬 폴더를 설정했다. `git check-ignore -v configs/local.env`는 .gitignore 16행, `git ls-files configs/local.env`는 출력 없음, `git status --ignored --short -- configs/local.env`는 !! 상태다. 환경 파일과 .venv-train은 추적하지 않는다.
- I1 검사 통과. 첫 샤드 24,719,106,144 bytes, 두 번째 11,520,258,240 bytes. 두 파일 모두 GGUF v3, split.no 0/1, split.count 2, 텐서 911+1=912. Qwen4-35B-A3B, qwen4exp. SHA256은 사용자 확인 결과를 따랐다. 가중치를 로드하거나 다시 받지 않았다.
- X0 부분 검증. .venv-train Python 3.12.10에 캐시 패키지를 RECORD 체크섬 확인 후 오프라인 설치했다. `python -m pip check` 결과 No broken requirements found. `pip freeze`에서 torch 2.14.1+cu130, torchvision 0.29.1+cu130, transformers 5.27.0, bitsandbytes 0.50.2, triton-windows 3.9.0.post30, tiktoken 0.14.0 확인. requirements.txt 직접 비교 결과 unsloth, unsloth_zoo, gguf 미설치. `import unsloth`는 ModuleNotFoundError.
- `nvidia-smi`에서 RTX 5060 Laptop GPU 사용률 0%, VRAM 사용 70 MiB, 여유 7,830 MiB. 가상환경 torch에서 BF16 True. RAM 31.43 GiB 중 가용 1.43~2.54 GiB, 마지막 확인 1.96 GiB. GPU 락 없음. 스모크 전 메모리를 많이 쓰는 앱을 닫아 주세요.
- X1 부분 검증. 가상환경에서 `python -B -m unittest discover -s tests/train -v` 8개 통과(0.213초). `python train/prepare_data.py`는 원본 CSV 연결 거부(WinError 10061). 실제 데이터와 해시는 미생성. `python train/train.py` 기본 검사는 모델을 확인한 뒤 data/processed/labels.json 부재로 중단했다.
- X2 CPU 검사. 첫 샤드에 내장된 chat template을 Transformers render_jinja_template으로 train/eval 샘플에 enable_thinking=False로 적용했다. 두 건 모두 생성 프롬프트가 빈 <think></think>로 끝나고 이어지는 부분은 각각 `activate_my_card<|im_end|>\n`, `card_arrival<|im_end|>\n`과 일치했다. 실제 토크나이저 경계, Unsloth 로딩과 GPU 5 step은 미검증이다. G1 리뷰 요청 전 단계이며 본 학습도 실행하지 않았다.
- PyPI, PyTorch, 원본 CSV 연결이 차단됐다. setup_env.ps1의 권한 상승 요청은 세션 정책상 자동 거부돼 사용자에게 네트워크 허용을 요청했다. 접근 허용 후 아래 설치와 데이터 준비 절차를 재실행하고 RAM 여유를 확인한 뒤 스모크만 진행한다.

## 2026-12-20 01:14 X2 BLOCKED

- BLOCKED: model download — `configs/local.env` 없음. 다운로드 진행률은 확인하지 않았다. `python train/train.py --smoke`는 입력 검사에서 종료했다. GPU 락 획득, GGUF 로드, 실제 5 step, 본 학습, 클라우드 실행, 모델 다운로드 모두 하지 않았다. G1 판정 대기 전 단계다.
- `train/train.py`와 `configs/train.yaml`에 I1~I3 검사, 로컬 전용 packed GGUF, auto offload, gradient checkpointing, D3/D4, assistant 라벨과 EOS만 학습하는 마스크, GPU 락, 로그, 어댑터 저장을 구현했다. 기본 실행은 파일 검사만 한다. 스모크는 manifest를 만들지 않는다.
- X3/X4 실행 경로도 구현했다. G1 이후 승인된 스텝만 `--full-steps N`으로 지정한다. 평가 앞 100행의 전후 loss를 기록한다. `train/export.py`는 q8_0 어댑터와 스키마 검증을 마친 manifest를 내보낸다. UD-Q4_K_XL 직접 병합 지원은 확인되지 않아 기본값은 merged_gguf=null이다. 현재 버전에서 16-bit 사본 없는 동일 quant 병합을 확인하기 전에는 `--direct-merge`를 쓰지 않는다.
- [GGUF](https://unsloth.ai/docs/get-started/fine-tuning-llms-guide/gguf-training) 및 [Qwen4](https://unsloth.ai/docs/models/qwen4/train) 공식 문서의 예시는 Hub 경로다. 두 로컬 샤드의 헤더 검사는 다운로드 완료를 보장하지 않는다. 로컬 경로 및 토크나이저 지원, 실제 P/T 경계, loss, 속도, RAM/VRAM 피크, 저장 및 병합은 미검증이다. GPU 작업 전 무거운 앱을 닫아 주세요.
- 대안은 `notebooks/kaggle_train.ipynb`이다. Kaggle T4 × 2 또는 같은 quant가 들어가는 Colab에 기존 샤드와 프로젝트 입력을 마운트한다. 크기와 데이터 해시를 확인하고 FP16 scale 8192를 적용한다. 로컬로 가져온 뒤 `python train/train.py --verify-run RUN_ID`로 확인한다. 노트북 코드 4셀 compile 성공, 실제 클라우드 실행 없음.

## 2026-12-20 01:14 X1 BLOCKED

- [PolyAI/banking77](https://huggingface.co/datasets/PolyAI/banking77) CC BY 4.0. 공식 dataset_infos.json의 ClassLabel 순서와 원본 CSV SHA256을 사용했다. 원문은 유지하고 seed 3407로 추출 후 채팅 메시지로 변환한다. `train/*.sample.jsonl`은 직접 작성한 형식 예시다.
- `python train/prepare_data.py`의 원본 CSV 연결이 WinError 10061로 거부됐다. 실제 processed 파일과 해시는 없다. 원본 파일이 따로 있으면 `--csv-dir DIR`을 쓸 수 있다. Antigravity A3에 합성 데이터를 쓰지 않는다.
- Python 3.12와 로컬 uv 캐시의 호환 패키지를 PYTHONPATH로 연결해 `python -B -m unittest discover -s tests/train -v` 8개 통과. 계약 픽스처, 합성 1200/385행 두 번 생성 시 바이트 일치, 마스킹, 샤드, 모의 5 step 로그와 저장 호출, manifest 검증 및 불일치 거부를 확인했다.

## 2026-12-20 01:14 X0 BLOCKED

- `nvidia-smi` 결과 RTX 5060 Laptop GPU, 8151 MiB 중 7772 MiB 여유, 드라이버 592.01, compute capability 12.0. RAM 31.43 GiB 중 당시 1.17 GiB 여유. 캐시 torch 2.14.1+cu130으로 get_device_name(0)과 is_bf16_supported() 결과 NVIDIA GeForce RTX 5060 Laptop GPU, True.
- Python 3.12 .venv-train 생성 중 ensurepip 임시 폴더 권한 오류가 발생해 내장 wheel로 pip 25.0.1을 준비했다. PyPI 연결 불가로 requirements 설치 실패. 캐시의 unsloth/unsloth_zoo 2026.11.12는 요구 버전보다 오래됐다. 가상환경에서 Unsloth import와 5개 버전 freeze는 미완료다. [Windows 설치 문서](https://unsloth.ai/docs/get-started/install/windows-installation)를 참고한 setup_env.ps1 구문 오류 0개.

### 실행 순서 (저장소 루트 PowerShell)

```powershell
$env:HF_HUB_OFFLINE = '1'
& ./train/setup_env.ps1
$python = '.venv-train/Scripts/python.exe'
& $python -m unittest discover -s tests/train -v
$env:HF_HUB_OFFLINE = '0'
try {
    & $python train/prepare_data.py
    if ($LASTEXITCODE) { throw 'Dataset preparation failed' }
    & $python train/prepare_data.py
    if ($LASTEXITCODE) { throw 'Dataset recheck failed' }
} finally { $env:HF_HUB_OFFLINE = '1' }
& $python train/train.py
```

샤드 다운로드 완료와 파일 검사 성공 후 `& $python train/train.py --smoke`로 5 step만 실행한다. run 폴더의 sample.txt, summary.json, train_log.jsonl과 실제 메모리 측정값을 확인한 뒤 G1 리뷰를 요청한다.
