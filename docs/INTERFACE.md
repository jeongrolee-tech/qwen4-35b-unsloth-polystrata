# 학습 ↔ 추론 인터페이스

학습(Codex)과 서빙·평가(Antigravity)는 이 문서와 `contracts/`로만 연결된다. 서로의 코드를 import하지 않는다.
이 문서와 `contracts/`는 Claude만 수정한다. 변경이 필요하면 자기 status 파일에 `INTERFACE CHANGE REQUEST:`로 남긴다.

```
           I1 베이스 GGUF (configs/local.env)
              │                      │
              ▼                      ▼
 Codex ── train/ ──────────► I4 artifacts/runs/<run_id>/ ──► Antigravity ── serve/ ── bench/
   │                              manifest.json                    ▲             │
   └── I2 data/processed/ ── I3 프롬프트 규칙 ─────────────────────┘     I5 API  ▼
                                                                       I6 results/
```

## I1. 베이스 모델 위치

| 키 (`configs/local.env`) | 뜻 |
|---|---|
| `QWEN4_GGUF_DIR` | 이미 받은 GGUF 폴더. 샤드 1, 2가 함께 있어야 한다. |
| `QWEN4_GGUF_SHARD1` | 샤드 1 파일 이름 (`...-00001-of-00002.gguf`). 학습과 서빙 모두 이 파일을 연다. |
| `QWEN4_QUANT` | 기본 `UD-Q4_K_XL`. |

- 아무도 베이스 모델을 새로 받지 않는다. 값이 비었거나 파일이 없으면 에러로 멈춘다.
- 모델의 신원은 `(quant, shard1 파일 이름, shard1 바이트 크기)`로 판단한다. 해시는 쓰지 않는다 (수십 GB 해싱은 느리다).
- 학습한 GGUF와 서빙하는 GGUF는 같은 파일이어야 한다. 2비트 GGUF로 학습한 어댑터는 그 파일의 반올림 오차를 주로 보정하므로 다른 quant에 옮기면 안 된다 (Unsloth gguf-training 문서).

## I2. 데이터 파일

생성: Codex `train/prepare_data.py`. 소비: 학습(`train.jsonl`), 평가(`eval.jsonl`, `labels.json`).

| 파일 | 형식 |
|---|---|
| `data/processed/labels.json` | 문자열 배열. banking77 라벨 77개, 데이터셋 ClassLabel 인덱스 순서. |
| `data/processed/train.jsonl` | 한 줄에 JSON 하나. `{"id", "label", "messages": [system, user, assistant]}` |
| `data/processed/eval.jsonl` | 한 줄에 JSON 하나. `{"id", "label", "messages": [system, user]}` (assistant 없음) |

규칙:
- `id`는 파일 안에서 유일하다. 형식 `train-00000`, `eval-00000`.
- `label`은 `labels.json`의 원소다. train의 assistant `content`는 `label`과 정확히 같다.
- 모든 행의 system 메시지는 I3의 시스템 프롬프트와 바이트 단위로 같다.
- UTF-8, LF 줄바꿈, BOM 없음.
- 기본 크기: train 1,200행 (banking77 train split에서 seed 3407로 무작위), eval 385행 (test split에서 라벨당 5개, seed 3407).
- 같은 명령을 다시 돌리면 같은 sha256이 나와야 한다.
- 실제 데이터가 나오기 전에는 `contracts/examples/*.sample.*` 픽스처로 개발한다.

## I3. 프롬프트와 채팅 포맷

시스템 프롬프트 (`<labels>` 자리에 `labels.json`을 한 줄에 하나씩):

```
You are a banking support router. Classify the customer message into exactly one intent label from the list below. Reply with the label only.

Labels:
<labels>
```

- user 메시지는 banking77 `text` 원문 그대로.
- thinking 모드는 양쪽 모두 끈다. Qwen4는 hybrid thinking 모델이다.
  - 학습: GGUF에 들어 있는 chat template으로 `tokenizer.apply_chat_template(messages, enable_thinking=False)`.
  - 서빙: 요청에 `chat_template_kwargs: {"enable_thinking": false}` (I5).
- 학습 문자열 = 생성 프롬프트 + 타깃. 같은 행을 `add_generation_prompt=True, enable_thinking=False`로 렌더링한 문자열 P가 학습 문자열의 앞부분과 정확히 같아야 한다. 빈 `<think></think>`가 있다면 P 쪽에 속한다. 서버가 실제로 받는 프롬프트가 P이므로, 이 규칙이 학습과 서빙의 포맷 일치를 보장한다.
- loss는 P 이후 (라벨과 종료 토큰)에만 건다. system 프롬프트가 길어서, 안 그러면 loss가 프롬프트 복원에 쓰인다.
- 평가 쪽은 프롬프트를 만들지 않는다. `eval.jsonl`의 `messages`를 그대로 보낸다. 그래서 프롬프트 일치는 `eval_sha256` 하나로 확인된다.

## I4. 학습 산출물과 manifest

```
artifacts/runs/<run_id>/
├── adapter/                LoRA (safetensors) + tokenizer. model.save_pretrained()
├── adapter_gguf/<name>.gguf  llama.cpp 형식 LoRA. save_pretrained_gguf(save_method="lora", quantization_method="q8_0")
├── merged_gguf/<name>.gguf   베이스와 같은 quant로 GGUF→GGUF 병합. 만들지 못하면 폴더 없음
├── train_log.jsonl         (선택) step별 loss
└── manifest.json           마지막에 쓴다
```

- `run_id` 형식: `YYYYMMDD-HHMM-<tag>` (예: `20261220-1530-b77-r16`). 정규식은 스키마에 있다.
- `manifest.json` 스키마: `contracts/run_manifest.schema.json`. 예시: `contracts/examples/run_manifest.example.json`.
- 완료 신호: `manifest.json`이 있으면 그 run은 끝난 것이다. `manifest.json.tmp`에 쓰고 rename한다. manifest 없는 run 폴더는 미완성이니 소비하지 않는다.
- `outputs.*` 경로는 run 폴더 기준 상대 경로, 슬래시(`/`) 구분. 병합을 못 했으면 `merged_gguf: null`.
- 16-bit 병합(`merged_16bit`)은 금지. 35B를 16-bit로 풀면 약 70GB라 RAM 32GB를 넘는다.

소비자(Antigravity)는 run을 쓰기 전에 아래를 확인하고, 하나라도 다르면 멈추고 보고한다.
1. manifest가 스키마를 통과한다.
2. `base_model.quant == QWEN4_QUANT`, `base_model.gguf_shard1 == QWEN4_GGUF_SHARD1`, `base_model.shard1_size_bytes ==` 로컬 shard1 크기.
3. `dataset.eval_sha256 ==` sha256(`data/processed/eval.jsonl`).

## I5. 서빙 API와 채점

| 엔진 | Base URL | 언제 |
|---|---|---|
| PolyStrata (`strata-poly`) | `http://127.0.0.1:8080/v1` | 기본 |
| llama.cpp `llama-server` | `http://127.0.0.1:8081/v1` | F1 실패 시 대체 |

서버는 `127.0.0.1`에만 연다. 두 서버를 동시에 띄우지 않는다 (GPU 락).

요청 (eval 행마다 하나):

```json
POST {base_url}/chat/completions
{
  "model": "<서버가 보고하는 모델 이름>",
  "messages": <eval 행의 messages 그대로>,
  "temperature": 0,
  "max_tokens": 32,
  "stream": false,
  "chat_template_kwargs": {"enable_thinking": false}
}
```

- 샘플링 값은 항상 명시한다. PolyStrata는 MTP가 켜져 있으면 값이 없을 때 greedy로 동작하지만, 그 동작에 기대지 않는다.
- PolyStrata 문서는 thinking을 끄는 필드의 위치를 명시하지 않는다. A1에서 실제로 꺼지는 형태를 확인하고, 다르면 CHANGE REQUEST를 올린다.

채점:
1. `prediction = choices[0].message.content`에서 `<think>...</think>` 블록을 지우고 앞뒤 공백을 지운다.
2. `correct = (prediction == label)`. 대소문자, 따옴표 보정 없음. 형식을 지키는 것도 학습 목표의 일부다.
3. `valid = (prediction in labels)`.

## I6. 평가 결과

```
results/<eval_id>/
├── predictions.jsonl   {"id", "label", "prediction", "correct", "valid", "latency_ms"}
├── metrics.json        아래 필드
└── speed.json          python polystrata.py benchmark --json 의 두 번째 실행 결과 (PolyStrata만)
results/COMPARE.md      bench/compare.py 가 생성
```

`eval_id` = `<case>-<engine>-<model>`. `model`은 `base` 또는 `run_id`.

| case | 엔진 | 모델 | 실행 조건 |
|---|---|---|---|
| `B0` | polystrata | 베이스 | 항상 |
| `F1` | polystrata | 해당 run의 `merged_gguf` | `merged_gguf`가 있고 PolyStrata가 로드할 때 |
| `B0L` | llamacpp | 베이스 | F1을 못 할 때 |
| `F2L` | llamacpp | 베이스 + `adapter_gguf` (`--lora`) | F1을 못 할 때 |

`metrics.json`:

```json
{
  "eval_id": "B0-polystrata-base",
  "case": "B0",
  "engine": "polystrata",
  "model": "base",
  "n": 385,
  "accuracy": 0.0,
  "valid_rate": 0.0,
  "latency_ms_p50": 0.0,
  "latency_ms_p95": 0.0,
  "eval_sha256": "<sha256 of data/processed/eval.jsonl>",
  "request": {"temperature": 0, "max_tokens": 32, "chat_template_kwargs": {"enable_thinking": false}},
  "server_args": "<서버 실행 인자 문자열>",
  "created_at": "<ISO8601>"
}
```

비교 규칙: 정확도는 `eval_sha256`과 `engine`이 같은 쌍끼리만 비교한다 (B0↔F1, B0L↔F2L). 엔진이 다른 수치는 같은 표에 두되 차이를 계산하지 않는다.

- `results/` 아래에는 전체 eval (`n == 385`) 결과만 둔다. 폴더 이름은 `eval_id`와 같다. 픽스처나 `--limit` 실행은 `outputs/` 아래에 쓴다 (git 무시). (REVIEW R08)
- `server_args`에 절대 경로를 쓰지 않는다. 모델 폴더는 `<QWEN4_GGUF_DIR>`로, 저장소 안 경로는 저장소 기준 상대 경로로 적는다. 결과 파일은 공개 저장소에 올라가므로 사용자 이름이 든 경로를 남기지 않는다. (REVIEW R07)
