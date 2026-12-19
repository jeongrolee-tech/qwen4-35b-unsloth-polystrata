# Codex 작업 지시문: Unsloth 학습 파이프라인

## 목표

Qwen4-35B-A3B `UD-Q4_K_XL` GGUF에 Unsloth로 banking77 의도 분류 LoRA를 학습한다. 결과는 `manifest.json`이 있는 run 폴더로 넘긴다. Antigravity는 그 폴더와 `data/processed/`만 보고 서빙·평가하므로, 형식은 `docs/INTERFACE.md`와 정확히 같아야 한다.

## 먼저 읽을 것 (순서대로)

1. `AGENTS.md`: 공통 규칙. 특히 다운로드 금지, GPU 락, 소유권.
2. `docs/INTERFACE.md` I1~I4: 네가 만드는 파일의 계약.
3. `docs/TASKS.md`의 Codex 섹션 (X0, X1, X2, X2K, X3, X4): 작업별 체크리스트와 검증 기준.
4. `docs/PLAN.md` 2~3절: 왜 이렇게 정했는지.
5. `contracts/run_manifest.schema.json`, `contracts/examples/`: 스키마와 픽스처.

## 네가 쓰는 파일

`train/**`, `configs/train.yaml`, `notebooks/**` (Kaggle 대체 시), `tests/train/**`, `docs/status/codex.md`.
생성물: `data/processed/**`, `artifacts/runs/**`. 그 밖의 파일은 읽기만 한다.

## 진행 순서

1. **X0 → X1**: GPU 없이 바로 시작한다.
2. 모델 다운로드 완료와 `configs/local.env` 작성 여부를 확인한다. 아직이면 status에 `BLOCKED: model download`로 적고 기다린다.
3. **X2** (GPU 락): 5 step 스모크. status에 `READY FOR REVIEW: G1`을 적고 **멈춘다**. 학습 90분을 버리지 않도록 G1에서 렌더링과 마스킹을 먼저 확인한다.
4. G1 결과에 따라 **X3 → X4** (로컬) 또는 **X2K** (Kaggle). X4 후 `READY FOR REVIEW: G3`.

## 문서에서 확인한 기술 메모

모두 Unsloth 공식 문서 (2026-12-20 확인). 문서 예시는 Hub repo 기준이라 로컬 경로 동작은 직접 확인해야 한다.

```python
# 문서의 로드 형태. 로컬 파일을 쓰도록 바꾸는 것이 X2의 첫 확인 사항이다.
model, tokenizer = FastLanguageModel.from_pretrained(
    model_name="unsloth/Qwen4-35B-A3B-GGUF",
    gguf_file="UD-Q4_K_XL/Qwen4-35B-A3B-UD-Q4_K_XL-00001-of-00002.gguf",  # 분할 GGUF는 첫 샤드
    gguf_packed=True,         # 16-bit로 풀지 않고 패킹 유지
    offload_layers="auto",    # GPU에 안 들어가는 층은 RAM에서 스트리밍
    max_seq_length=1024,
)
model = FastLanguageModel.get_peft_model(
    model, r=16, lora_alpha=16, lora_dropout=0, bias="none",
    target_modules=["q_proj", "k_proj", "v_proj", "o_proj", "in_proj_qkv", "in_proj_z", "out_proj"],
    use_gradient_checkpointing="unsloth", random_state=3407,
)
# SFTConfig: per_device_train_batch_size=1, gradient_accumulation_steps=4, warmup_steps=5,
#            learning_rate=2e-4, optim="adamw_8bit", weight_decay=0.001, seed=3407, packing=False
model.save_pretrained_gguf(out, tokenizer, save_method="lora", quantization_method="q8_0")  # 어댑터 GGUF
```

- 설치: `pip install -U unsloth unsloth_zoo "transformers>=5.18" "gguf>=0.17.0" tiktoken`. Windows 추가 의존성은 [Windows 설치 문서](https://unsloth.ai/docs/get-started/install/windows-installation)를 따른다.
- 로컬 로드: 항상 `HF_HUB_OFFLINE=1`로 실행한다. `model_name`에 `QWEN4_GGUF_DIR`, `gguf_file`에 `QWEN4_GGUF_SHARD1`을 주는 형태부터 시도한다. 네트워크 에러가 나면 다운로드를 허용하지 말고 status에 `BLOCKED`로 적는다.
- 전문가 LoRA (`target_parameters`)는 쓰지 않는다. 전문가, router, engram, vision은 고정이다.
- 병합: `quantization_method`가 원본 quant와 같으면 16-bit 사본 없이 GGUF→GGUF로 병합한다고 문서가 말한다. `UD-Q4_K_XL`에 맞는 값을 찾아 쓴다. 16-bit 경로가 필요하면 병합하지 않는다 (`merged_gguf: null`). 35B 16-bit는 약 70GB라 RAM을 넘는다.
- RTX 5060은 bf16을 지원한다. Kaggle T4는 fp16이라 import 전에 `UNSLOTH_FP16_INIT_SCALE=8192`를 설정한다.
- Kaggle은 T4 x2와 Internet을 켠다. 공식 노트북 `Kaggle-Qwen4_(35B_A3B)-GGUF_Conversational_Q4_K_XL.ipynb`를 출발점으로 쓴다.

## 학습과 서빙의 포맷 일치 (가장 중요)

`docs/INTERFACE.md` I3대로 한다. X2에서 아래를 확인해 status에 붙인다.

1. eval 행 하나를 `apply_chat_template(messages, add_generation_prompt=True, enable_thinking=False)`로 렌더링한 문자열 P.
2. 같은 행에 gold label을 assistant로 붙여 `enable_thinking=False`로 렌더링한 학습 문자열 T.
3. T가 P로 시작한다. loss 마스크는 P 이후 (라벨과 종료 토큰)에만 걸린다. 빈 `<think></think>`가 있다면 P 쪽에 들어가야 한다.

## 하지 말 것

베이스 모델 다운로드, 16-bit 병합, 전문가 LoRA, thinking 학습, 하이퍼파라미터 스윕, `serve/`·`bench/`·`contracts/`·`docs/` 수정 (status 제외), git push.

## 보고 형식

`docs/status/codex.md`에 AGENTS.md의 형식으로 쓴다. G1에 필요한 수치: 로드 시간, s/step, 최대 VRAM과 RAM, step별 loss, 위 P/T 확인 결과. G3에 필요한 수치: run_id, max_steps, 학습 시간, loss 처음/마지막 10 step 평균, eval loss 전후, 각 산출물 크기, 병합 성공 여부와 이유.
