# 코드 리뷰 R1: Codex 학습 파이프라인 + Antigravity 서빙·평가

- 일시: 2026-12-20, B0 평가 완료(18:12) 이후
- 기준: `master` `8fd838d` + 작업 트리. 에이전트 파일은 아직 하나도 커밋되지 않았다 (untracked).
- 리뷰어: Claude
- 방법: 두 에이전트 코드를 모두 읽었다. 테스트 두 벌을 다시 돌렸다. 결과 파일을 다시 집계했다. 설치된 패키지 소스를 확인했다. 디스크에서 모델 사본을 찾았다.
- 출처 표기
  - (실측): 이 리뷰에서 직접 실행하거나 확인했다.
  - (보고): 에이전트의 status 기록이다.
  - (문서): 공식 문서다.
  - (추정): 근거가 있는 추론이다.
- 수정 지시문: [Codex](handoff/codex-fixes-r1.md), [Antigravity](handoff/antigravity-fixes-r1.md)

> **12-20 후속 결정 (일지 J13)**
> - 사용자는 다른 작업 때문에 앱을 닫을 수 없다. 그래서 학습은 Kaggle로 간다.
> - 7절 표의 0, 2, 4a 단계는 건너뛰고 4b로 간다. B0L(5단계)은 바로 돌릴 수 있다.
> - 지시문은 개정판을 따른다.
>
> **12-20 20:15 [후속 점검 1](#후속-점검-1-12-20-2015)**: R02, R04, R07, R08, R12, R13 수정 확인. G2 통과. 새 발견 R15~R17.

## 한눈에 보기

- **학습은 아직 0 step이다.**
  - Codex는 X0(환경)과 X1(데이터)을 끝냈다.
  - X2 로컬 진단은 가중치를 읽는 중에 가용 RAM이 269 MiB까지 떨어졌고, 보호 기준에 걸려 멈췄다 (보고).
  - 완성까지 가장 긴 경로가 학습이다.
- **서빙은 B0 베이스라인까지 끝났다.**
  - 385행 정확도는 71.95% (277/385), valid 98.70%다 (실측, 다시 집계).
  - G2는 조건부 통과다.
- **완성을 막는 문제는 3개다.**
  - 학습이 실행되지 않았다 (R01).
  - Kaggle 경로에서 bf16을 잘못 판정한다 (R02).
  - 학습본을 서빙할 현실적인 경로는 llama.cpp뿐인데, 아직 설치도 검증도 하지 않았다 (R03).
- **곧바로 고칠 문제**
  - GPU 락의 소유자를 확인하지 않는다 (R04).
  - Windows 우회 코드가 Git 밖에 있어 재현되지 않는다 (R05).
  - 결과 파일에 사용자 이름이 든 절대 경로가 있다 (R07).
- **모델 중복 다운로드는 없다** (실측).

## 게이트 상태

| 게이트 | 상태 | 근거 |
|---|---|---|
| G1 스모크 | **통과** (12-21 01:06, 사전 승인 기준) | 로컬 5 step, 132.35 s/step, R16 3/458. [밤 실행 점검](#밤-실행-점검-12-21-0300) |
| G2 베이스라인 | **통과** (20:15) | [G2 판정](#g2-판정-조건부-통과), [후속 점검 1](#후속-점검-1-12-20-2015) |
| G3 학습 산출물 | **통과** (12-21 03:10) | 스키마, 신원 3가지, `--verify-run`, eval loss 0.562 → 0.217, 서버가 LoRA 적재. 후속 R20 |
| G4 최종 | **통과** (12-21 03:10, 조건 R20, R23) | B0L 68.83% → F2L 77.66%, 같은 조건 지연 358 → 369 ms. COMPARE = metrics = 직접 재집계. README 결과 요약 |

## 발견 사항

| ID | 심각도 | 영역 | 내용 | 담당 |
|---|---|---|---|---|
| [R01](#r01) | 차단 | 학습 | 학습 0 step. 로컬에서 되는지 아직 판정하지 못했다 | 사용자, Codex |
| [R02](#r02) | 차단 | 학습 (Kaggle) | `train/train.py:90`이 T4를 bf16 지원으로 잘못 판정한다 | Codex |
| [R03](#r03) | 차단 | 학습↔서빙 | 병합본이 나올 가능성이 낮다. 대체 경로인 llama.cpp는 설치되지 않았다 | Antigravity, Codex |
| [R04](#r04) | 높음 | 협업 | `serve/common.ps1:88`은 락 파일이 있기만 하면 통과한다. 남의 락으로도 서버가 뜬다 | Antigravity |
| [R05](#r05) | 높음 | 재현성 | Triton 한글 경로 우회가 Git 밖 `.venv-train/probe_local.py`와 셸 환경에만 있다 | Codex |
| [R06](#r06) | 높음 | 학습 (Kaggle) | 노트북을 한 번도 돌리지 않았다. 36GB 업로드를 전제하고, 자리표시자가 비어 있고, `pip install -U`를 쓴다 | Codex |
| [R07](#r07) | 높음 | 공개 | 사용자 이름이 든 절대 경로가 커밋 대상 파일 4개에 있다 | Antigravity |
| [R08](#r08) | 중간 | 평가 | 픽스처 실행이 `eval_id=B0-polystrata-base`로 기록돼 COMPARE.md에 B0가 두 줄이다 | Antigravity |
| [R09](#r09) | 중간 | 측정 | B0 속도는 가용 RAM 0.49 GiB에서 쟀다. `--cold-q2-lut`는 손실 압축이다 | Antigravity (재측정함, [R24](#r24)) |
| [R10](#r10) | 중간 | 학습↔서빙 | 학습 프롬프트와 서버 프롬프트가 토큰 단위로 같은지 확인하지 않았다 | Antigravity, Codex |
| [R11](#r11) | 중간 | 학습 | 내보내기 경로를 검증하지 않았다 (어댑터 GGUF 저장, `ud-q4_k_xl` 병합 이름) | Codex |
| [R12](#r12) | 낮음 | 평가 | `.venv-bench`에 jsonschema가 없어서, 손으로 쓴 스키마 사본 (약 115줄)이 실제로 쓰인다 | Antigravity |
| [R13](#r13) | 낮음 | 협업 | `local.env` 파서가 3벌이고 BOM 처리가 서로 다르다 | Antigravity |
| [R14](#r14) | 낮음 | 문서 | 평가·비교 실행 명령이 `serve/README.md`에 없다 | Antigravity |
| [R15](#r15) | 높음 | 협업 | 19:15 GPU 락이 남아 있는데 llama-server는 이미 꺼졌다. B0L 결과 없음 | Antigravity, 사용자 |
| [R16](#r16) | 중간 | 학습↔서빙 | Codex의 R10 토큰 수 (619)는 Unsloth 보정이 빠진 토크나이저로 쟀다. 실제 학습 경로는 458로 서버와 같다 | Codex |
| [R17](#r17) | 낮음 | 공개 | 생성물 `notebooks/b77-input.zip`이 Git 대상이었다 | Claude (수정함) |
| [R18](#r18) | 중간 | 서빙 | PowerShell 5.1에서 `Stop` + 네이티브 `2>&1`이 stderr 첫 줄에 예외를 낸다 (실행 전 수정) | Antigravity (수정함) |
| [R19](#r19) | 중간 | 설계 | 밤 시간 상한이 재로드와 학습 전후 평가를 빼고 계산됐다 (실행 전 수정) | Claude, Codex (수정함) |
| [R20](#r20) | 높음 | 학습 | Unsloth LoRA GGUF 내보내기가 winget 설치를 시도하다 실패했다 | Codex (수정함) |
| [R21](#r21) | 높음 | 서빙 | 한글 경로가 PowerShell 5.1의 네이티브 stdout에서 CP949로 깨져 F2L이 LoRA를 못 찾았다 | Antigravity (수정함) |
| [R22](#r22) | 중간 | 측정 | B0L과 F2L의 지연이 다른 조건 (앱 열림 / 닫힘)에서 측정됐다 | Antigravity (재측정함) |
| [R23](#r23) | 낮음 | 협업 | Codex의 새 파일이 아직 Git에 없다 (Antigravity는 커밋함) | Claude (사용자 요청으로 커밋함) |
| [R24](#r24) | 중간 | 측정 | 엔진 속도 비교: PolyStrata만 앱이 열린 상태에서 쟀고, llama.cpp에는 같은 속도 벤치마크가 없었다. PolyStrata 정확도가 가용 RAM에 따라 움직인다 | Antigravity (재측정함) |

---

## 1. 에이전트 간 구현 충돌

**파일 소유권 위반은 없다** (실측, `git status`).
- Claude 소유 파일의 변경은 Claude 것뿐이다. `contracts/`와 `docs/INTERFACE.md`는 그대로다.
- 에이전트 파일은 모두 자기 경로에 있다.
- Codex가 `configs/local.env`를 만든 것은 사용자의 요청이었다 (보고).

<a id="r04"></a>
**R04. GPU 락 소유자를 확인하지 않는다 (높음)**
- **Codex 쪽은 정확하다.**
  - `train.py`는 `open("x")`로 락을 원자적으로 만든다.
  - 자식 프로세스는 락의 토큰을 대조한다.
  - 끝날 때 자기 토큰일 때만 락을 지운다 (`train/train.py:205-227`).
- **Antigravity 쪽은 존재만 확인한다.**
  - `Assert-GpuLockPresent`는 락 파일이 있는지만 본다 (`serve/common.ps1:88-98`).
  - 그래서 Codex가 학습 중이어도 `start_polystrata.ps1`이 통과하고 서버를 띄운다.
  - 32GB RAM에서 학습과 서버가 동시에 돌면 둘 다 죽는다 (PLAN 2절).
  - `-SkipGpuLockCheck` 스위치 (`serve/start_polystrata.ps1:218`)는 검사를 아예 건너뛴다. 이것도 같은 구멍이다.
- **고칠 것**
  - 락 내용이 `antigravity`로 시작하지 않으면 서버를 띄우지 않는다.
  - 스위치는 지운다. 점검은 `-DryRun`이 이미 한다.

<a id="r13"></a>
**R13. `local.env` 파서가 3벌이다 (낮음)**
- 세 곳에서 따로 읽는다.
  - `train/inputs.py:12`는 `utf-8-sig`로 읽는다.
  - `bench/manifest.py:32`는 `utf-8`로 읽는다.
  - `serve/common.ps1`에도 파서가 하나 있다.
- 메모장으로 저장하면 BOM이 붙을 수 있다. 그러면 첫 줄 키를 bench만 읽지 못한다.
- 지금은 첫 줄이 주석이라 문제가 없다 (실측: 첫 바이트가 `#`). `utf-8-sig` 한 단어만 바꾸면 된다.

**그 밖에 충돌이 아닌 것**
- `.locks/`에 서버 로그, 인자, PID, 런타임 설정이 있다. git이 무시하는 경로라서 공개 문제는 없다.
- manifest를 검증하는 코드가 양쪽에 있다 (`train.py verify_run`, `bench/manifest.py`). 같은 스키마 파일을 읽는 한 충돌하지 않는다. 손으로 쓴 사본은 R12에서 다룬다.

## 2. 학습 결과와 추론 코드의 호환성

| 계약 | 학습 쪽 (Codex) | 추론 쪽 (Antigravity) | 판정 |
|---|---|---|---|
| 데이터 (I2) | `prepare_data.py`. 공식 CSV 체크섬을 확인하고, 두 번 생성해 해시가 같다 (보고) | `eval.py`가 `eval_sha256`을 기록 | **일치** (실측: 세 해시 = Codex status = B0 metrics) |
| 프롬프트 (I3, I5) | `inputs.encode`. P = `add_generation_prompt=True, enable_thinking=False`. 학습 문자열이 P + label로 시작하는지 검사하고, loss는 label과 EOS에만 준다 (`train/inputs.py:59-78`) | `messages`를 그대로 보내고 `chat_template_kwargs`로 thinking을 끈다 | 문자열 수준은 일치 (Codex가 템플릿 렌더로 확인, 보고). **토큰 수준은 미확인** → [R10](#r10) |
| manifest (I4) | `export.publish`. jsonschema로 검증하고, tmp → rename으로 쓰고, 덮어쓰기를 거부한다 | `manifest.py`가 소비자 확인 3가지를 한다 | **일치** |
| 산출물 경로 | 상대 경로. run 폴더 밖이면 거부 (`train.py:33-40`) | resolve한 뒤 파일이 있는지 확인 | **일치** |
| 학습본 서빙 | 로컬 + `--direct-merge`일 때만 병합. Kaggle이면 parser가 병합을 막는다 (`train.py:192`) → `merged_gguf: null` | `-RunDir`은 `--require-merged`. null이면 A5로 | 연결은 맞다. 하지만 → [R03](#r03) |

<a id="r03"></a>
**R03. 학습본을 서빙할 경로 (차단)**
- **Kaggle로 가면 `merged_gguf`는 항상 null이다.**
  - `train.py:192`가 병합을 막고, 노트북 셀 4도 `merged_gguf is None`을 assert한다.
  - TASKS X4의 "X2K 결과에 대해 병합만" 모드는 구현되지 않았다.
- **로컬에서 학습이 되더라도 병합은 확실하지 않다.**
  - `quantization_method="ud-q4_k_xl"`을 Unsloth가 "같은 quant 병합"으로 알아보는지 확인하지 않았다. 문서 예시는 `q4_k_m`과 `q8_0`뿐이다 (문서).
  - 문서는 "낮은 비트로 재양자화하면 작은 LoRA가 지워질 수 있다"고 경고한다 (문서).
- **결론: 필수 기준을 채울 현실적 경로는 llama.cpp의 B0L↔F2L이다** (PLAN 1절 필수 기준의 두 번째 선택지).
- **그런데 llama.cpp가 아직 없다.**
  - `third_party/llama.cpp`가 없다 (실측).
  - 두 가지가 미검증이다. llama.cpp가 Qwen4(`qwen4exp`)를 지원하는지, 그리고 Gated DeltaNet 모듈 (`in_proj_qkv`, `in_proj_z`, `out_proj`)에 LoRA가 적용되는지.
- **조치**
  - B0L은 학습과 무관하므로 지금 준비하고, GPU가 비는 시간에 먼저 돌린다.
  - F2L 직전에 서버 로그에서 어댑터 텐서가 몇 개 적용됐는지 확인한다.

<a id="r10"></a>
**R10. 학습과 서빙의 프롬프트가 토큰 단위로 같은지 (중간)**
- 두 쪽은 같은 GGUF 내장 템플릿을 각자 렌더링한다.
- 서버가 기본 system 프롬프트를 덧붙이거나 think 태그를 다르게 처리하면, 학습한 P와 서빙한 P가 달라진다. 그러면 F2L이나 F1의 개선 폭이 줄어든다.
- 확인 방법 (비용이 작다)
  - 같은 5행 (`eval-00000`~`00004`)에 대해 서버의 `usage.prompt_tokens`와 Codex의 `len(P)`를 대조한다.
  - 같은 토크나이저라면 두 수가 같아야 한다.

## 3. 공식 문서와 구현의 일치

| 항목 | 문서 | 구현 | 판정 |
|---|---|---|---|
| GGUF 로드 | `model_name="unsloth/Qwen4-35B-A3B-GGUF"` (Hub), `gguf_file`=repo 내부 경로, `gguf_packed=True`, `offload_layers="auto"` (문서) | `model_name`=로컬 폴더, `gguf_file`=샤드 이름, `local_files_only=True` (`train.py:95-97`) | 인자는 일치. 로컬 경로 동작은 문서에 없다. 문서는 "첫 샤드를 넘기면 나머지는 이어서 받는다"고 한다. 오프라인에서 둘째 샤드를 찾는지 X2에서 확인해야 한다 |
| LoRA 대상 | q, k, v, o, `in_proj_qkv`, `in_proj_z`, `out_proj`. 전문가 고정 | `configs/train.yaml` 동일. 집합 검사 (`train.py:52`), 학습 파라미터 이름 검사 (`train.py:105-109`) | **일치** |
| 하이퍼파라미터 | r16, alpha16, dropout0, batch1, accum4, lr 2e-4, warmup5, adamw_8bit, wd 0.001, seed 3407 | `configs/train.yaml` 동일 | **일치** |
| 버전 | transformers ≥ 5.18, gguf ≥ 0.17.0. FP16 scale은 unsloth 2026.12.9+ | 설치: unsloth 2026.12.13, transformers 5.18.0, gguf 0.19.0 (보고) | **일치** |
| bf16 / fp16 | Unsloth 내부 판정은 compute capability ≥ 8 (`unsloth/models/_utils.py:5359`, 실측) | `torch.cuda.is_bf16_supported()` (`train.py:90`). 기본값이 에뮬레이션을 포함한다 (실측: 설치된 torch 소스) | **불일치** → [R02](#r02) |
| T4 FP16 | `UNSLOTH_FP16_INIT_SCALE=8192` | `where != local`일 때 설정 (`train.py:247-248`), 노트북 셀 1 | 일치. 단 R02 때문에 fp16 경로를 타지 않을 수 있다 |
| LoRA 내보내기 | `save_pretrained_gguf(save_method="lora", quantization_method="q8_0")` | `export.py:39-40` 동일 | 일치. 실행은 미검증 → [R11](#r11) |
| 같은 quant 병합 | quant가 원본과 같으면 16-bit 사본 없이 병합. 저비트 재양자화 경고 (문서) | `quant.lower()` = `"ud-q4_k_xl"`. 기본은 꺼짐 | 이름 인식은 미검증. 꺼져 있어 안전하다 |
| PolyStrata 설치 | `--custom-gguf`로 기존 파일 지정 | `setup.py --setup --custom-gguf --no-start`. 릴리즈 태그 고정 (`main`의 릴리즈 아카이브가 404, 보고) | **일치** |
| RTX 5060 플래그 | `--cold-q2-lut --tail-skip 4 --defer-rank 4`, 8K | `configs/serve.json` 동일. kv q8_0, reserve 640 MiB | **일치** |
| 속도 측정 | `benchmark --json`을 두 번 돌려 두 번째를 저장 | `bench/speed.py` 동일 | 일치. 수치는 → [R09](#r09) |
| thinking 끄기 | (PLAN 미해결 질문 4, 해소) | `chat_template_kwargs`. 단건에서 `reasoning_content: null` (보고). B0 출력 385건에 `<think>` 0건 (실측) | **일치** |
| llama.cpp | PR #33626 이후 빌드, `--lora` (문서) | `start_llamacpp.ps1`이 `--lora`로 `127.0.0.1:8081`에 띄운다 | 스크립트만 있다. 바이너리가 없다 → [R03](#r03) |

<a id="r02"></a>
**R02. T4에서 bf16을 잘못 판정한다 (차단, Kaggle 경로)**
- **원인**
  - 설치된 torch의 `is_bf16_supported(including_emulation=True)`는 compute capability가 8 미만이면 bf16 텐서를 만들어 보고 성공하면 True를 낸다 (실측: 소스).
  - T4는 7.5다. 텐서는 만들어질 수 있다 (추정).
  - 그래서 Kaggle에서 `bf16=True, fp16=False`로 학습을 시작할 수 있다.
  - Unsloth 자신은 capability ≥ 8로 판정해 T4를 False로 본다 (실측: 소스).
- **결과**: 둘 중 하나가 된다. Trainer가 bf16 미지원으로 실패하거나, 에뮬레이션으로 아주 느리게 돈다. 어느 쪽이든 문서가 권하는 fp16 + scale 8192 경로를 타지 않는다.
- **고칠 것**: `from unsloth import is_bfloat16_supported`를 쓴다. 한 줄이다.

<a id="r11"></a>
**R11. 내보내기 경로를 검증하지 않았다 (중간)**
- `save_pretrained_gguf(save_method="lora")`는 90분 학습이 끝난 뒤에야 처음 실행된다.
- 이 호출이 llama.cpp 변환 도구를 받거나 빌드하려 하는지 모른다 (추정: 기존 Unsloth GGUF 저장은 llama.cpp 도구를 썼다). Windows에서 빌드가 필요하면 X4에서 막힌다.
- 어댑터 safetensors는 내보내기 전에 저장된다 (`train.py:157`). 하지만 GGUF 변환만 다시 하는 경로는 없다.
- **고칠 것**: 스모크 run에서 어댑터 GGUF 저장까지 미리 시험한다. 어댑터만 저장하므로 비용이 작다.

## 4. 8GB VRAM 환경에서 실행 가능성

**서빙은 된다** (보고 + 실측).
- B0 385행을 끝냈다.
- 최대 VRAM은 7.02 GiB / 8 GiB이고, 여기에 예약 640 MiB가 포함된다. 최대 RAM은 28 GiB다.
- 남는 여유는 VRAM 약 1 GiB, RAM은 거의 없다.

<a id="r01"></a>
**R01. 학습은 아직 판정하지 못했다 (차단)**
- **1 step 진단은 GPU 단계에 가지 못했다.**
  - 관측된 VRAM 최대가 204 MiB였다.
  - 가중치를 읽기 시작하고 27초 만에 가용 RAM이 1,831 → 269 MiB로 떨어졌다 (보고).
- **"로컬 불가"의 증거는 아니다.** 시작할 때부터 가용 RAM이 1.8 GiB뿐이었다. 무거운 앱이 열려 있었다.
- **디스크 의존이 크다.**
  - 두 샤드 합계는 33.75 GiB로, 물리 RAM 31.4 GiB보다 크다.
  - 그래서 auto offload는 일부를 SSD에서 읽어야 하고, 속도는 SSD와 페이지 캐시에 좌우된다 (추정).
- Codex의 보호 기준 (가용 RAM 512 MiB, 커밋 여유 4 GiB)은 유지한다. 이 기준 덕분에 시스템이 멈추지 않았다.
- **판정 절차**
  1. 사용자가 앱을 닫는다.
  2. 가용 RAM을 기록한다.
  3. 1 step을 돌리고, 통과하면 5 step 스모크를 돌린다.
  4. s/step ≤ 45이고 보호 기준에 걸리지 않으면 로컬에서 학습한다. 아니면 Kaggle로 간다 (TASKS G1).
- Kaggle (T4 16 GB × 2)에서는 VRAM이 문제가 아니다. 대신 R02와 R06이 남아 있다.

## 5. 불필요한 모델 중복 다운로드

**없다** (실측).
- 모델 폴더에는 샤드가 두 개뿐이다.
  - 크기: 24,719,106,144 bytes와 11,520,258,240 bytes.
  - 수정 시각은 12-20 00:14와 00:23이다. 에이전트의 첫 기록 (01:14)보다 앞선다.
- 사용자 폴더를 9단계 깊이까지 `*Qwen4*35B*.gguf`로 찾았다. 위 두 파일뿐이다.
- HF 캐시에는 Qwen4가 없다. Qwen3 계열만 있고, 날짜가 모두 12-09 이전이다.
- 저장소 안의 `.gguf`는 `third_party/PolyStrata`의 상류 테스트 픽스처 2개뿐이다. 상류 git이 추적하는 파일이다.

**방지 장치가 작동 중이다.**
- `train.py`는 시작할 때 `HF_HUB_OFFLINE=1`을 건다 (`train.py:16`).
- `setup_polystrata.ps1`은 `--custom-gguf`만 쓰고, 실행 전후에 `third_party/`에 새 GGUF가 없는지 검사한다.

**다운로드는 아니지만 알아둘 것**
- PolyStrata가 모델 폴더에 두 파일을 만들었다.
  - `*.tmaclut` 캐시: 10,318,053,384 bytes (9.61 GiB).
  - `.gguf.done` 표식.
- 저장소 밖이라 커밋될 위험은 없다.
- 병합본을 PolyStrata에 올리면 같은 크기의 캐시가 하나 더 생긴다 (추정).

**Kaggle**
- TASKS X2K는 Kaggle 안에서 모델을 받는 것을 허용했다. 로컬 중복 다운로드가 아니기 때문이다.
- 그런데 노트북은 반대로 로컬 샤드 36GB를 업로드한다고 전제한다 → [R06](#r06).

<a id="r06"></a>
**R06. Kaggle 노트북 (높음)**
- 한 번도 실행하지 않았다.
- `expected_size = None`이고 데이터 해시 3개가 빈 문자열이다. 이대로면 첫 셀에서 멈춘다. 값은 이미 확정됐다 (Codex status 14:16).
- 셀 2의 `pip install -U -r train/requirements.txt`는 Kaggle에 설치된 CUDA용 torch를 바꿀 수 있다 (추정). 공식 Unsloth Kaggle 노트북의 설치 셀을 따르는 편이 안전하다.
- 모델은 Kaggle 안에서 Hub로 받고 shard1 크기를 대조한다. 그러면 36GB 업로드가 필요 없다.
- 받기 전에 디스크 여유를 확인한다. `/kaggle/working`은 저장 상한이 있다 (추정).

## 6. Public GitHub에 올라가면 안 되는 파일

**이미 막혀 있다** (실측, `git status --ignored`).
- `configs/local.env`
- `.venv-train/`, `.venv-bench/`. banking77 원본 CSV도 `.venv-train/banking77/`에 있어 함께 막힌다.
- `artifacts/`
- `third_party/` (1.2 GB)
- `.locks/`. 서버 로그와 절대 경로가 들어 있다.
- `__pycache__/`

비밀값 (HF 토큰, API 키) 패턴은 0건이다 (실측, grep).

<a id="r07"></a>
**R07. 고쳐야 커밋할 수 있다 (높음)**

사용자 이름이 든 절대 경로 (`C:\Users\<사용자>\...`)가 다음 파일에 있다 (실측).

| 파일 | 위치 |
|---|---|
| `results/B0-polystrata-base/metrics.json` | `server_args` |
| `results/smoke-polystrata-base/metrics.json` | `server_args` |
| `results/COMPARE.md` | 4절 Run Metadata |
| `docs/status/antigravity.md` | 모델 경로, 서버 인자 |

- 원인은 `bench/eval.py:108-114`다. 서버 인자를 그대로 기록한다.
- 규칙을 INTERFACE I6에 추가했다: 모델 폴더는 `<QWEN4_GGUF_DIR>`, 저장소 안 경로는 상대 경로로 적는다.

**커밋해도 되는 것, 주의할 것**
- `data/processed/*.jsonl` (2.5 MB + 0.8 MB)
  - banking77은 CC BY 4.0이라 재배포할 수 있다.
  - README에 출처를 적어 두었다 (`README.md:77`).
- `results/smoke-polystrata-base/`
  - 결과가 아니라 픽스처 실행이다. results 밖으로 옮긴다 → [R08](#r08).

## 7. 실제 실행 순서

GPU가 하나뿐이라 학습 쪽을 먼저 돌린다. 완성까지 가장 긴 경로이기 때문이다. Antigravity는 그동안 CPU 작업을 하고, GPU가 비면 B0L을 돌린다.

| 단계 | 누가 | GPU | 할 일 | 끝난 기준 |
|---|---|---|---|---|
| 0 | 사용자 | | 무거운 앱을 닫는다 (VS Code, Chrome, ChatGPT, Docker Desktop) | 가용 RAM 기록 |
| 1 | Codex | | R02, R05 수정 | `tests/train` 통과 |
| 1' | Antigravity | | R04, R07, R08 수정. llama.cpp 바이너리 설치 | `tests/bench` 통과, `llama-server --version` |
| 2 | Codex | 예 | 1 step → 5 step 스모크 (어댑터 GGUF 저장 시험 포함) | `READY FOR REVIEW: G1` |
| 3 | Claude | | G1: 로컬인지 Kaggle인지, `max_steps` | status에 판정 |
| 4a | Codex | 예 | 로컬: 본 학습 + (선택) 병합 → manifest | `--verify-run` 통과 |
| 4b | 사용자, Codex | Kaggle | Kaggle: 노트북 → run 폴더를 `artifacts/runs/`로 복사 | `--verify-run` 통과 |
| 5 | Antigravity | 예 | GPU가 빌 때 (4b 동안이면 바로): B0L 385행, R10 토큰 대조 | `results/B0L-llamacpp-base`, n=385 |
| 6 | Claude | | G3: 스키마, 신원 3가지, loss 감소 | |
| 7 | Antigravity | 예 | 병합본이 있으면 A4 F1 (B0 속도를 같은 조건으로 다시 잼). 없으면 F2L | n=385, eval_sha256 동일 |
| 8 | Antigravity | | A6 `bench.compare` | COMPARE.md |
| 9 | Claude | | G4. README에 실행 명령과 결과 요약 | |

```powershell
# 0. 가용 RAM (GiB). GPU 작업 직전에 잰다.
[math]::Round((Get-CimInstance Win32_OperatingSystem).FreePhysicalMemory / 1MB, 1)

# 2. Codex. R05를 고친 뒤 새 PowerShell에서 수동 환경 변수 없이 실행한다.
$py = '.venv-train/Scripts/python.exe'
& $py -B train/train.py --one-step
& $py -B train/train.py --smoke

# 4a. G1 판정 뒤
& $py -B train/train.py --full-steps <G1 값> --direct-merge
& $py -B train/train.py --verify-run <run_id>

# 5. Antigravity: B0L
New-Item -ItemType File .locks/gpu.lock -Value "antigravity A5 $(Get-Date -Format o)" -ErrorAction Stop
.\serve\start_llamacpp.ps1
.venv-bench\Scripts\python.exe -m bench.eval --base-url http://127.0.0.1:8081/v1 `
  --eval data/processed/eval.jsonl --labels data/processed/labels.json `
  --out results/B0L-llamacpp-base --case B0L --engine llamacpp --model base
.\serve\stop_server.ps1
Remove-Item .locks/gpu.lock

# 7. F2L (병합본이 없을 때)
.\serve\start_llamacpp.ps1 -RunDir artifacts/runs/<run_id>
#   eval은 --out results/F2L-llamacpp-<run_id> --case F2L --model <run_id>

# 8.
.venv-bench\Scripts\python.exe -m bench.compare
```

`bench.eval`과 `bench.compare`의 인자는 `--help`로 확인했다 (실측). 나머지 명령은 각 스크립트의 인자 정의를 따랐고, 아직 실행하지 않았다.

## 8. 미구현 및 미검증 사항

**미구현** (코드가 없다)
- llama.cpp 설치. 스크립트만 있다 (R03).
- Kaggle 결과에 병합만 하는 모드 (TASKS X4). 선택 사항으로 낮춘다. 필수 기준은 B0L↔F2L로 채운다.
- F1, B0L, F2L 결과, 그리고 COMPARE.md의 전후 표.
- README의 실행 명령과 결과 요약 (G4).

**미검증** (코드는 있지만 돌린 적이 없다)
- Unsloth가 로컬 폴더 경로에서 오프라인으로 분할 GGUF를 여는지.
- 8 GB / 32 GB에서 로드한 뒤 1 step이 도는지. s/step, VRAM과 RAM 최대치.
- Unsloth 로더의 토크나이저로 `encode` 경계 검사를 통과하는지. Codex는 transformers 5.27의 변환기로 1,585행을 확인했다 (보고). Unsloth 경로에서는 아직이다.
- 어댑터 GGUF 저장과 같은 quant 병합 (R11).
- Kaggle 노트북 전체 (R06).
- PolyStrata가 병합 GGUF를 여는지 (MTP 헤드, PLE 샤드).
- llama.cpp가 Qwen4를 지원하는지, 그리고 Gated DeltaNet LoRA가 적용되는지 (R03).
- 학습과 서빙의 프롬프트 토큰이 일치하는지 (R10).
- RAM 상태와 무관하게 PolyStrata 예측이 같은지 (R09).
- RAM을 비운 상태의 PolyStrata 속도 (R09).

<a id="r09"></a>
**R09. 측정 조건 (중간)**
- **속도는 하한으로만 쓴다.**
  - B0의 decode 37.4 / 29.0 tok/s는 가용 RAM이 0.49 GiB일 때 잰 값이다 (보고).
  - 같은 기종의 공식 실측은 60.3~68.2 tok/s다 (문서).
  - 비교에 쓰기 전에 앱을 닫고 다시 잰다.
- **정확도는 "PolyStrata 설정에서의 정확도"다.**
  - `--cold-q2-lut`는 cold 전문가를 53% 압축하는 손실 압축이다 (보고, serve/README).
  - 그래서 B0의 71.95%는 원본 UD-Q4_K_XL의 정확도가 아니다.
  - 같은 플래그끼리 비교하면 문제가 없다. 엔진이 다른 B0와 B0L의 수치는 차이를 계산하지 않는다 (I6).
- **RAM 상태가 예측을 바꾸는지 확인한다.**
  - 어떤 전문가가 hot이고 어떤 전문가가 cold인지가 RAM 상태에 따라 달라지면, 같은 입력에도 예측이 달라질 수 있다 (추정).
  - 다시 잴 때 B0 앞 20행을 다시 평가해 예측이 같은지 확인한다.

<a id="r08"></a>
**R08. 픽스처 실행의 eval_id (중간)**
- `eval.py`는 `eval_id`를 `case-engine-model`로 만든다 (`bench/eval.py:210`). 이것은 I6대로다.
- 그런데 픽스처 3행 실행이 `results/smoke-polystrata-base/`에 `eval_id=B0-polystrata-base`로 기록됐다.
- 그래서 COMPARE.md 1절에 B0가 두 줄 (n=385, n=3) 나온다 (실측).
- **고칠 것**
  - 픽스처는 results 밖 (`outputs/`, git 무시)으로 옮긴다.
  - `--out` 폴더 이름이 `eval_id`와 다르면 `eval.py`가 거부한다.

<a id="r12"></a>
**R12. 손으로 쓴 스키마 사본 (낮음)**
- `bench/manifest.py:95-210`은 jsonschema가 없을 때 쓰는 손 검증이다.
- `.venv-bench`에 jsonschema가 없으므로 (실측: `ModuleNotFoundError`) 지금은 이 사본이 실제 검증기다.
- 스키마를 바꾸면 사본과 어긋난다.
- **고칠 것**: jsonschema를 설치한다 (pip은 허용 목록). 사본은 지우고 스키마 파일 하나만 기준으로 삼는다.

<a id="r14"></a>
**R14.** `serve/README.md`에 서버 기동은 있지만 `bench.eval`과 `bench.compare` 명령은 없다. G4 전에 넣는다.

<a id="r05"></a>
**R05. Windows 우회 코드 (높음, 1절과 7절에 걸침)**
- **증상**: 저장소 경로에 한글이 있어 Triton 캐시 경로가 디코딩 오류를 냈다. 기본 임시 폴더에는 빌드 권한이 없었다 (보고).
- **지금의 우회**
  - Git 밖의 `.venv-train/probe_local.py`가 `tempfile.mkdtemp`를 바꿔 끼운다.
  - 셸 환경 변수로 Triton 캐시를 상대 경로로 바꾼다.
- **문제**
  - 문서화된 명령 `python train/train.py --one-step`만으로는 Codex의 실행이 재현되지 않는다.
  - 다음 세션이나 사용자가 같은 오류를 다시 만난다.
- **고칠 것**: 우회를 `train/` 안의 추적되는 코드로 옮기고, 왜 필요한지 한 줄 남긴다.

## G2 판정: 조건부 통과

TASKS G2의 세 항목을 실제 산출물로 확인했다.

- **요청 형식이 I5와 같다** (실측).
  - `bench/client.py`의 `build_chat_payload`를 확인했다.
  - `metrics.json`의 `request`는 `temperature 0`, `max_tokens 32`, `chat_template_kwargs {"enable_thinking": false}`다.
  - 평가 요청은 `stream=False`다.
- **채점 테스트가 통과한다** (실측). `tests/bench`가 12/12 통과했다. 검사 대상은 `<think>` 제거, 정규화 없는 정확 일치, 중단 후 재개할 때 중복이 없는지다.
- **B0 수치가 타당하다** (실측).
  - n=385, id 중복 0, `eval_sha256`이 실제 파일과 같다.
  - 정답 277, valid 380이다.
  - 무효 5건은 thinking 누출이 아니다.
    - 4건은 `get_virtual_card`라고 답했다. 정답 라벨은 `getting_virtual_card`다.
    - 1건은 `**top_up_by_cash_or_cheque**`처럼 마크다운 굵게로 답했다.
    - `<think>`는 0건이다.
  - 다음 6개 라벨은 5문항 중 하나도 맞히지 못했다 (0/5). 학습으로 나아질 여지가 가장 큰 곳이다.
    - `order_physical_card`
    - `card_arrival`
    - `getting_virtual_card`
    - `get_physical_card`
    - `topping_up_by_card`
    - `beneficiary_not_allowed`
- **서버를 내리고 락을 풀었다** (실측). `.locks/`에 `gpu.lock`과 `server.pid`가 없다.

**조건**
- R07과 R08을 고친 뒤에 커밋한다.
- 속도 수치는 RAM이 바닥난 상태의 하한이다. 비교에 쓰기 전에 다시 잰다 (R09).
- 정확도 베이스라인은 그대로 쓴다.

## 잘 된 점

- **Codex**
  - 데이터가 바이트 단위로 재현된다. 공식 CSV 체크섬을 확인했고, 두 번 생성해 해시가 같다.
  - 학습 문자열이 P로 시작하는지와 토큰 경계를 코드로 검사한다 (`train/inputs.py:64-74`).
  - 진단에 메모리 보호 기준을 두고 지켰다. 그 결과 32GB 노트북이 멈추지 않았다.
- **Antigravity**
  - 평가를 중단했다가 다시 돌려도 중복이 생기지 않고, 다른 `eval_sha256`이 섞이면 거부한다.
  - `127.0.0.1` 바인딩을 강제한다.
  - 설치 전후에 다운로드를 검사한다.
  - 측정이 끝나면 서버를 내리고 VRAM이 0 MiB가 됐는지까지 확인한다.

---

## 후속 점검 1 (12-20 20:15)

- 기준: `9ec4ffb` + 작업 트리. status 최신 항목은 Codex 19:14, Antigravity 18:12다.
- 방법: 수정된 코드를 읽었다. `tests/bench`를 다시 돌렸다. 락, 프로세스, 서버 로그를 확인했다. 프롬프트 토큰 수를 세 가지 방법으로 다시 쟀다 (CPU만 사용).

### 수정 현황

| ID | 상태 | 근거 |
|---|---|---|
| R02 | 수정됨 (보고) | Unsloth `is_bfloat16_supported()` 사용. 모의 테스트 `train/test_kaggle.py` |
| R04 | 수정됨 (실측) | `serve/common.ps1:98`이 락의 첫 단어가 `antigravity`인지 본다. `-SkipGpuLockCheck` 없음 |
| R06 | 준비됨, 미실행 | 노트북과 입력 ZIP 준비 (보고). Kaggle 실행은 사용자 차례다 |
| R07 | 수정됨 (실측) | 커밋 대상 파일에 사용자 폴더 경로 0건. 남은 곳은 ignore 대상 (`configs/local.env`, `outputs/`)뿐이다 |
| R08 | 수정됨 (실측) | 픽스처는 `outputs/smoke/`로 옮겼다. `bench/eval.py:191-204`가 폴더 이름 ≠ eval_id, results 아래 `--limit` 실행을 거부한다 |
| R09 | 표기됨 (실측) | COMPARE.md에 "작업 중 측정 (하한)"이 있다 |
| R10 | 확인됨 (실측) | [R16](#r16). 학습 경로와 llama.cpp 서버 모두 eval-00000이 458 토큰이다 |
| R12, R13 | 수정됨 (실측) | `bench/manifest.py`가 jsonschema를 쓰고 local.env를 utf-8-sig로 읽는다. `tests/bench` 16/16 통과 |
| R03 | 진행 중 | llama.cpp 설치됨. B0L 첫 시도가 중단됐다 ([R15](#r15)) |
| R05, R11 | 보류 | Kaggle 결정으로 미뤘다 (일지 J13) |
| R14 | 미확인 | |

<a id="r15"></a>
### R15. 남은 GPU 락 (높음, Antigravity · 사용자)

- `.locks/gpu.lock` 내용은 `antigravity A5-B0L 2026-12-20T19:15`다 (실측, 20:14).
- `.locks/server.pid`의 llama-server (PID 25048)는 돌고 있지 않다. `nvidia-smi`는 0 MiB다 (실측).
- 서버 로그는 기동 41초 뒤, 네 번째 요청을 받는 중에 끝난다. 오류 줄은 없다 (실측). 서버는 `Start-Process`로 분리 실행했다. 원인은 확인하지 못했다.
- B0L 결과 폴더는 어디에도 없다 (실측). Antigravity status는 18:12 이후 갱신되지 않았다.
- 지금 이 락이 막는 작업은 B0L뿐이다. Codex는 로컬 GPU를 쓰지 않는다.
- 첫 요청 prefill은 458 토큰에 29초 (15.6 tok/s)였다. 다음 요청부터는 접두사 캐시 덕분에 요청당 약 1초였다 (실측, 서버 로그). 385행 전체는 10분 안팎으로 추정한다.
- 실행 인자는 `-c 8192 --jinja -fa on --cache-type-k q8_0 --cache-type-v q8_0 --n-cpu-moe 40`이다. 점검 시점의 가용 RAM은 0.93 GiB였다 (실측).
- 규칙상 남의 락은 지우지 않는다. 그래서 정리는 Antigravity나 사용자가 한다 ([지시](handoff/antigravity-fixes-r1.md#p0-4-r15-남은-락-정리와-b0l-재시도)).

<a id="r16"></a>
### R16. Codex의 R10 토큰 수는 다른 토크나이저로 잰 값이다 (중간, Codex)

같은 다섯 행의 len(P)를 다시 쟀다. 렌더링은 `add_generation_prompt=True`, `enable_thinking=False`다.

| 방법 | eval-00000 | 00001 | 00002 | 00003 | 00004 |
|---|---:|---:|---:|---:|---:|
| Unsloth 보정 경로 (실측): `gguf_packed._extra_gguf_config_archs()` 안에서 `AutoTokenizer` | 458 | 451 | 455 | 456 | 456 |
| llama.cpp 서버 (실측): B0L 첫 요청의 `prompt eval` 로그 | 458 | | | | |
| Codex 보고 | 619 | 612 | 616 | 617 | 617 |

- 차이는 모든 행에서 161로 같다. 행마다 다른 부분 (사용자 질문)은 똑같이 잘리고, 공통 부분인 77개 라벨 목록에서만 차이가 난다.
- **원인**
  - 이 GGUF의 `tokenizer.ggml.pre`는 transformers가 모르는 `qwen4`다. transformers 단독으로는 아키텍처 `qwen4exp`부터 거부한다 (실측).
  - Unsloth는 여기에 Qwen 3.5 분할 규칙을 덧붙인다 (`unsloth/models/gguf_packed_archs.py:1821-1827`).
  - 보정이 없으면 `_my`가 `_`와 `my`로 갈라진다 (추정). 라벨 77개의 밑줄은 모두 176개다 (실측).
  - 보정 경로와 `llama-tokenize` 둘 다 `activate_my_card`를 `activate`, `_my`, `_card` 3토큰으로 자른다 (실측).
- **결론**
  - 실제 학습 경로 (`FastLanguageModel.from_pretrained(..., gguf_packed=True)`, `train/train.py:108`)는 서버와 같은 토큰을 본다. R10은 닫는다.
  - Codex 표는 보정이 빠진 경로로 잰 값이다 (추정. 측정 코드가 Git에 없다). 학습 길이 614~674도 같은 이유로 약 160 길게 잡혔다. 1024 상한까지 여유가 더 있다.
- **남은 위험**: Kaggle의 Unsloth나 transformers 버전에서 이 보정이 빠지면, 학습은 서버와 다른 토큰열로 진행된다. 오류도 나지 않는다. 그래서 학습 코드에 토큰 수 검사를 넣는다 ([Codex 지시 P0-4](handoff/codex-fixes-r1.md#p0-4-r16-토크나이저-일치-검사)).

<a id="r17"></a>
### R17. 입력 ZIP이 Git 대상이었다 (낮음, Claude)

- `notebooks/b77-input.zip` (105,941 bytes)은 ignore되지 않았다 (실측). 코드나 데이터를 바꿀 때마다 다시 만드는 생성물이다.
- `.gitignore`에 `notebooks/*.zip`을 추가했다.

### G2: 통과

- 조건이던 R07, R08을 고쳤다 (실측).
- 남은 조건은 속도 재측정 (R09)이었다. 사용자가 앱을 닫을 수 없어서, 재측정 대신 "작업 중 측정 (하한)" 표기로 바꿨다 (일지 J13).
- 에이전트 파일 커밋은 각 에이전트가 한다. R07 때문에 걸어 둔 커밋 보류는 푼다.

### 다음

1. 사용자: Antigravity 창을 확인한다. 멈춰 있으면 R15 지시를 전달한다.
2. Codex: P0-4 (R16 검사)를 넣고 ZIP을 다시 만든다.
3. 사용자: Kaggle에서 노트북 ①~④ (스모크)를 돌리고 G1 REPORT를 전달한다.
4. Antigravity: B0L 385행.

---

## 밤 실행 점검 (12-21 03:00)

사용자가 자는 동안의 로컬 실행이다. 명령은 `.\train\run_night.ps1; .\serve\run_night_eval.ps1`, run_id는 `20261221-0034-night-09842198`이다. 일지 J17.

### 결과 요약 (실측)

| 단계 | 결과 |
|---|---|
| 스모크 | 5 step, 132.35 s/step (step 2~5 평균), R16 3/458, loss 5개 유한 |
| G1 사전 승인 | 통과 → `max_steps` 60 |
| 본 학습 | 60 step, 3,444초. step 11 이후 47~54초. eval loss 0.562 → 0.217 |
| 자원 | VRAM 최대 5,210 MiB. 가용 RAM 최저 537 MiB (로드 중, 보호 기준 512) |
| 내보내기 | 실패 후 복구 (R20). `adapter-q8_0.gguf` 35,096,928 bytes, 텐서 200개 |
| F2L | llama-server가 LoRA를 적재 (`/lora-adapters`: id 0, scale 1.0). 77.66% (299/385), valid 100% |

<a id="r18"></a>
### R18. PowerShell 5.1의 stderr 예외 (중간, Antigravity, 수정함)

- `$ErrorActionPreference = "Stop"` 상태에서 `& $py ... 2>&1`을 실행하면 stderr 첫 줄에서 예외가 난다. 이 PC (5.1.26100)에서 재현했다 (실측).
- `-DryRun`은 이 경로를 지나지 않아서 잡지 못했다. 경고 한 줄에 F2L이 끊길 수 있었다.
- `Invoke-NativeCommand`로 바꿨다. exit 0과 exit 3을 실제로 돌려 확인했다.

<a id="r19"></a>
### R19. 밤 시간 상한 (중간, Claude, 수정함)

- G1 상한 180 s/step에 5시간 상한을 붙이면서 재로드와 학습 전후 평가 (eval 100행 두 번)를 빼먹었다. 180이면 약 4.6시간이다.
- 6시간으로 올렸다. 실제로는 2시간 13분 만에 학습이 끝났다.

<a id="r20"></a>
### R20. LoRA GGUF 내보내기 (높음, Codex)

- 원인 (코드 확인): `unsloth_zoo/llama_cpp.py`의 `install_llama_cpp(just_clone_repo=True)`는 llama.cpp 폴더가 없으면, 변환 스크립트만 필요한데도 소스를 받기 전에 빌드 도구를 검사하고 winget 설치를 시도한다 (2683~2694행). 소스 폴더가 있으면 설치 없이 넘어간다 (2634~2640행).
- 복구: 서버와 같은 커밋 `165d8a2fe`의 소스 (`third_party/llama.cpp-src`)로, 저장된 어댑터를 CPU에서 변환했다. 재학습, 시스템 설치, 가중치 다운로드는 하지 않았다.
- 변환 세부: 원본 GGUF는 30개 층의 `in_proj_qkv`와 `in_proj_z`를 `attn_qkv_gate` 하나로 합쳐 둔다. Codex가 두 LoRA를 rank 32 하나로 합치고 B를 2배 했다. alpha가 16 그대로라 rank가 32가 되면 배율이 절반이 되므로 맞는 보정이다. F2L의 정확도 향상과 형식 100%가 간접 증거다.
- **남은 일 (G3 조건)**: 복구 코드 (`export_only.py`, `finish_export.py`)가 Git 밖 `artifacts/` 안에 있다. `train/`으로 옮기고 테스트 하나를 붙인다. 밤 실행의 내보내기도 `UNSLOTH_LLAMA_CPP_PATH`를 이 소스 폴더로 두게 한다.

<a id="r21"></a>
### R21. 한글 경로의 CP949 해석 (높음, Antigravity, 수정함)

- `start_llamacpp.ps1`이 `bench/manifest.py --json`의 stdout에서 LoRA 절대 경로를 읽는다. Python의 UTF-8을 PowerShell 5.1이 CP949로 해석해 저장소 폴더 이름이 깨졌고, F2L이 "LoRA GGUF not found"로 끝났다 (실측).
- `serve/common.ps1`에서 출력 인코딩을 UTF-8로, `PYTHONUTF8=1`로 맞췄다. B0L은 stdout에 한글 경로가 없어서 드러나지 않았다.

<a id="r22"></a>
### R22. 지연 측정 조건 (중간, Antigravity, 재측정함)

- B0L은 12-20 21:00, 앱이 열린 상태 (가용 RAM 2.5 GiB)에서, F2L은 12-21 03:00, 앱을 닫은 상태 (19.4 GiB)에서 쟀다. COMPARE 2절의 p50 815 → 369 ms는 LoRA 효과가 아니라 조건 차이일 수 있다.
- 같은 조건에서 B0L을 다시 잰다. 기존 결과는 `outputs/`에 보존한다.
- 재측정 (03:02~03:05, 실측): 385개 예측이 이전과 모두 같았다 (greedy 재현성). 지연 p50/p95는 B0L 358/870 ms, F2L 369/849 ms. 앞서 보인 815 ms는 측정 조건 탓이었다. LoRA를 붙여도 지연은 거의 같다.

<a id="r23"></a>
### R23. 새 파일 Git 미등록 (낮음, Codex, Antigravity)

- Codex 세션은 `.git` 쓰기가 막혀 있었다. 각 에이전트가 자기 경로만 커밋한다.
- 해결 (12-21, 사용자 요청): Claude가 Codex 파일 25개를 고치지 않고 `[codex]` 메시지로 커밋했다 (`78c353e`). 커밋 전 확인 (실측): 모두 Codex 경로, 사용자 폴더 경로·이메일·토큰 없음, 가장 큰 파일 `train.jsonl` 2.4 MiB, `tests/train` 9개와 `train` 11개 통과, `eval.jsonl` SHA-256이 결과의 `eval_sha256`과 같다.

### 정확도 해석 (실측)

- 엄격 채점: 68.83% → 77.66% (+8.83 pp). 바뀐 답은 틀림→맞음 41건, 맞음→틀림 7건.
- B0L의 무효 29건 중 23건이 마크다운을 썼다 (21건은 `**라벨**` 그대로). 마크다운을 벗기고 채점하면 B0L은 280/385 (72.73%)다. 이 기준으로도 F2L이 +4.94 pp 높다.
- 고친 41건 중 12건은 형식만, 29건은 분류 자체를 고쳤다. 학습은 형식과 분류 둘 다에 효과가 있었다.
- 채점 규칙 (I6)은 바꾸지 않는다. 엄격 채점이 계약이고, 관대 채점은 해석용 참고치다.

### G1: 통과 (사전 승인 기준)

- R16, 스모크 5 step의 유한 loss, 보호 기준 미발동, s/step 132.35 ≤ 180. `night-run.md`의 기계적 기준을 모두 만족했다.

### G3: 통과

- manifest 스키마 검증 (직접 실행), 신원 3가지 (베이스 샤드 크기, 데이터 해시 3개, 학습 설정), `train/train.py --verify-run` (직접 실행): 모두 통과.
- loss 감소: 학습 loss 평균 0.710 (step 1~10) → 0.129 (step 51~60), eval loss 0.562 → 0.217.
- 조건: R20의 복구 코드를 `train/`으로 옮긴다.

### G4: 통과 (조건 R20, R23)

- COMPARE.md의 수치를 원본 metrics와 대조했다. 맞음/틀림 전환 수 (41 / 7 / +34)는 predictions에서 직접 다시 셌다.
- 결론 "학습 후 정확도가 올랐다"는 같은 엔진, 같은 평가셋 해시, 같은 요청 설정에서 나온 수치로 뒷받침된다. 형식 효과를 뺀 관대 채점으로도 +4.94 pp다.
- README에 실행 명령과 결과 요약을 넣었다.
- 완성 조건: R20 (내보내기 복구 코드를 `train/`으로), R23 (두 에이전트의 새 파일 커밋).

### 후속 확인 (12-21 03:10)

- **R20 해결 (직접 실행)**: 복구 코드가 `train/export_only.py`로 옮겨졌다. `python -B train/export_only.py 20261221-0034-night-09842198`을 다시 돌리면 같은 SHA-256 (`ae9c375d…`)의 GGUF를 만들고, 기존 GGUF와 manifest는 바꾸지 않는다 (실행 전후 해시 동일). 밤 실행 워커는 Unsloth를 불러오기 전에 `UNSLOTH_LLAMA_CPP_PATH`를 llama.cpp 소스로, `UNSLOTH_AUTO_INSTALL=0`으로 둔다. 병합 테스트는 rank 32로 합친 ΔW가 두 원래 ΔW를 이어 붙인 것과 같은지 본다. `tests/train` 9개, `train` 11개 통과.
- **R23 절반**: Antigravity가 `1670cce`로 커밋했다. 31개 파일이 모두 자기 경로이고, 사용자 폴더 경로, 비밀값, 1 MB 넘는 파일, `0.0.0.0` 바인딩이 없다 (직접 확인). Codex는 세션에서 `.git/index.lock` 쓰기가 막혀 커밋하지 못했다. AGENTS.md상 남의 경로는 커밋하지 않으므로, 사용자가 Codex에게 Git 쓰기를 허용하거나 직접 `train/`, `tests/train/`, `configs/train.yaml`, `notebooks/`, `data/processed/`, `docs/status/codex.md`를 커밋해야 한다.

<a id="r24"></a>
### R24. 엔진 속도 공정 재측정 (중간, Antigravity, 재측정함, 12-21 10:45)

- 문제: PolyStrata 속도는 12-20 새벽, 가용 RAM 0.49 GiB에서 쟀다 (R09). B0 평가 (12-20 저녁)도 앱이 열린 상태였다. llama.cpp는 앱을 닫은 새벽에 쟀고 같은 속도 벤치마크가 없었다. 두 엔진의 속도를 나란히 놓을 수 없었다.
- 조치: Claude가 Chrome, Slack, Zoom을 닫아 가용 RAM을 9.5에서 19.4 GiB로 늘렸다 (사용자 승인). Antigravity의 `serve/run_r24_bench.ps1`이 시작 전 가용 RAM 19 GiB 이상을 확인하고, PolyStrata 385행 평가와 속도 측정, 같은 API 벤치마크로 llama.cpp 측정을 이어서 했다. 시작 시 가용 RAM 19.52 GiB, 5분 8초. 첫 시도는 PolyStrata를 띄우는 단계에서 "Access is denied"로 멈췄고 두 번째 시도에서 떴다. 첫 시도의 원인은 확인하지 못했다.
- 결과 (직접 대조, 실측):

  | 항목 | PolyStrata 12-20 (0.49 GiB) | PolyStrata 12-21 (19.5 GiB) | llama.cpp 12-21 |
  |---|---:|---:|---:|
  | 정확도 | 71.95% (277) | 73.51% (283) | 68.83% (265) |
  | 형식이 맞는 비율 | 98.70% | 99.22% | 92.47% |
  | 385행 지연 p50 / p95 | 1,675 / 2,308 ms | 516 / 609 ms | 358 / 870 ms |
  | 생성 속도 (API, 4회 평균) | 41.7 tok/s | 80.7 tok/s | 34.8 tok/s |
  | 생성 속도 (자체, 짧은 / 2,959토큰) | 37.4 / 29.0 tok/s | 78.2 / 78.0 tok/s | |
  | VRAM 최대 (API) | 6.78 GiB | 7.09 GiB | 3.51 GiB |

- 해석:
  - 같은 조건에서 PolyStrata의 생성 속도는 llama.cpp의 2.3배다. 분류 답은 라벨 하나 (2~9토큰)라 385행 지연에는 거의 드러나지 않는다.
  - llama.cpp의 API TTFT p95 5,781 ms는 4회 중 한 번, 캐시가 빈 상태의 397토큰 프롬프트에서 나온 값이다. 표본이 작아 꼬리 값으로 엔진을 판정하지 않는다.
  - PolyStrata는 답 31개가 바뀌었다 (틀림→맞음 12, 맞음→틀림 6). llama.cpp는 조건을 바꾼 재측정 (앱 열림 → 닫힘)에서도 0개였다. PolyStrata는 시작할 때의 가용 RAM에 맞춰 전문가를 RAM 사본과 모델 파일 중 어디서 읽을지 정한다 (`docs/DETAILS.md`, `--ram-keep-gib` 절). Antigravity의 12-20 로그 기록에는 그때 RAM에 고정한 전문가가 1,024 MiB뿐이었다고 적혀 있다 (보고). 배치가 바뀌면 계산 경로가 바뀌어 greedy 답도 바뀔 수 있다 (추정).
  - 각 조건을 한 번씩만 쟀으므로, 1.56 pp가 RAM 때문인지 실행마다 생기는 흔들림인지는 가르지 못했다. 가르려면 같은 조건에서 PolyStrata 385행을 한 번 더 돌려 답이 모두 같은지 본다.
- G4 판정은 바뀌지 않는다. 학습 전후 비교는 llama.cpp 안에서만 한다 (I6).
- 재현성 확인 (10:54~10:57, 실측, 직접 대조): 같은 조건 (앱을 닫음, 가용 RAM 약 20 GiB)에서 PolyStrata 385행을 한 번 더 돌렸다 (`outputs/r24-repeat/`). 281/385 (72.99%)로, 10:39 실행 (283/385)과 답 19개가 달랐다. 앱이 열린 12-20 실행과는 28개, 10:39 실행과는 31개가 달랐다. 그래서 "앱이 열려 RAM이 부족해서 정확도가 낮았다"는 추정은 지지되지 않는다. 같은 조건의 재실행끼리도 19개가 다르다.
- 대신 배치는 서버를 띄울 때마다 달라진다 (엔진 로그 `third_party/PolyStrata/terminal/strata-*.log`, 직접 확인):

  | 서버 시작 (엔진이 본 여유 RAM) | VRAM의 전문가 | RAM 우선 예산 | PCIe 측정 → 전문가 교체 수 |
  |---|---:|---:|---:|
  | 12-20 17:58 (0.0 GiB) | 1,757 / 10,496 | 1,024 MiB | 3.6 GB/s → 8 |
  | 12-21 10:39 (15.3 GiB) | 1,700 / 10,496 | 7,973 MiB | 3.6 GB/s → 8 |
  | 12-21 10:54 (16.0 GiB) | 1,730 / 10,496 | 8,697 MiB | 28.2 GB/s → 36 |

  VRAM 밖의 전문가는 `--cold-q2-lut`로 2비트 LUT 경로를 쓸 수 있다. 시작할 때의 RAM, VRAM, PCIe 측정값이 조금만 달라도 배치가 바뀌고, 배치가 바뀌면 계산 경로가 바뀌어 greedy 답이 달라진다 (로그와 맞아떨어지는 설명, 추정). 같은 서버 세션 안에서는 10개 요청의 답이 모두 같았다 (Antigravity A1 시험, 보고).
- 결론: PolyStrata 정확도는 한 번의 값으로 읽지 않는다. 같은 조건 두 번의 차이는 0.52 pp였다. 학습 전후 비교에 결과가 재현되는 llama.cpp를 쓴 판단 (R03)이 이 결과로 더 단단해졌다.
