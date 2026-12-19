# Antigravity 작업 지시문: PolyStrata 서빙과 벤치마크

## 목표

PolyStrata로 Qwen4-35B-A3B `UD-Q4_K_XL`을 로컬 OpenAI 호환 API로 띄우고, 같은 평가셋에서 베이스와 학습본의 정확도와 속도를 잰다. 결과는 `results/COMPARE.md` 하나로 모은다. 학습본은 Codex가 `artifacts/runs/<run_id>/manifest.json`으로 넘긴다. 형식은 `docs/INTERFACE.md`와 정확히 같아야 한다.

## 먼저 읽을 것 (순서대로)

1. `AGENTS.md`: 공통 규칙. 특히 다운로드 금지, GPU 락, 소유권.
2. `docs/INTERFACE.md` I1, I4 (소비자 확인), I5, I6: 네가 읽고 쓰는 파일과 API의 계약.
3. `docs/TASKS.md`의 Antigravity 섹션 (A0~A6): 작업별 체크리스트와 검증 기준.
4. `docs/PLAN.md` 2~3절: 왜 이렇게 정했는지.
5. `contracts/examples/`: 실제 데이터가 나오기 전 개발용 픽스처.

## 네가 쓰는 파일

`serve/**`, `bench/**`, `configs/serve.*`, `tests/bench/**`, `docs/status/antigravity.md`.
생성물: `results/**`. 설치: `third_party/**` (git 제외). 그 밖의 파일은 읽기만 한다.

## 진행 순서

1. **A0** (PolyStrata 설치, 모델 없이)와 **A2** (평가 하네스, 픽스처로)를 GPU 없이 바로 시작한다.
2. 모델 다운로드 완료와 `configs/local.env` 작성 여부를 확인한다. 아직이면 status에 `BLOCKED: model download`로 적는다.
3. GPU는 Codex의 스모크(X2)가 먼저다. `.locks/gpu.lock`이 풀리면 **A1 → A3** (GPU 락). 끝나면 `READY FOR REVIEW: G2`.
4. Codex의 X4 (`READY FOR REVIEW: G3`)를 기다리는 동안 **A6** `bench/compare.py`를 B0 결과로 먼저 만든다.
5. manifest가 생기면 **A4**. F1이 불가능하면 **A5**. 마지막에 **A6** 리포트.

## 문서에서 확인한 PolyStrata 메모

출처: PolyStrata `docs/models/qwen4.md`, README, `docs/INSTALL.md`, `docs/BACKENDS.md` (2026-12-20 확인). 일부 플래그는 문서 요약에서 왔으니 실제 `--help`로 확인한다.

- 구조: `polystrata.py` 런처가 엔진 `strata-poly`를 자식 프로세스로 돌린다. Qwen4는 `strata-poly` 엔진, `--family qwen4`. 분할 GGUF는 shard 1만 주면 shard 2 (PLE 테이블)를 자동으로 연다.
- 설치 (Windows): `START-HERE.bat ... --yes --no-start`. 미리 빌드된 CUDA 13 엔진을 받는다. Python 3.12와 자체 venv (`terminal/.venv`)를 만든다. 드라이버 580 이상 필요 (이 PC는 592.01).
- **모델 다운로드 방지**: `START-HERE.bat --family qwen4 --model UD-Q4_K_XL`만 주면 36GB를 받는다. 반드시 `--custom-gguf <QWEN4_GGUF_DIR>/<QWEN4_GGUF_SHARD1>`를 쓴다. 먼저 `START-HERE.bat --inspect <file>`로 헤더만 확인한다.
- 이름 충돌 주의: setup의 `--model`은 크기 이름 (`UD-Q4_K_XL`), 엔진의 `--model`은 GGUF 경로다.
- 설정 파일: `terminal/strata-<model>.json` (키 `exe`, `args`, `port`, `gpu`, `host`). 엔진 플래그는 `args`에 넣는다. 바꿀 때는 `START-HERE.bat --setup`.
- 이 PC와 같은 기종 (RTX 5060 Laptop 8GB / 32GB, Windows, CUDA 13)의 공식 측정: `UD-Q4_K_XL`, 8K 문맥, `--cold-q2-lut --tail-skip 4 --defer-rank 4`로 60.3~68.2 tok/s, VRAM 6,132 MiB. 이 설정에서 시작한다.
- 쓸 만한 플래그: `--kv q8_0`, `--max-context` (엔진) / `--context` (setup), `--ram-experts-mib <MiB>` (RAM 상한), `--vram-reserve-mib`, `--no-draft` 또는 `--mtp off`, `--threads`.
- RAM floor가 32GB로 이 PC와 같다. 서버를 띄우기 전에 다른 무거운 앱을 닫아 달라고 status에 적는다.
- API: `http://127.0.0.1:8080/v1/chat/completions`. 관리용 `GET /api/models/current`, `POST /api/models/load`. 웹 UI는 `http://127.0.0.1:8080`.
- thinking: 노력 단계 `xhigh / high (기본) / low / off`. 끄는 방법은 `enable_thinking: false`라고만 적혀 있고 필드 위치는 없다. `chat_template_kwargs`부터 시도한다 (I5). 꺼도 빈 `<think></think>`가 올 수 있고 PolyStrata가 content로 정리한다.
- MTP가 켜져 있으면 샘플링 값을 빼먹은 요청은 greedy가 된다. 우리는 항상 `temperature: 0`을 명시한다.
- LoRA 플래그는 문서 어디에도 없다. 학습본은 병합 GGUF를 `--custom-gguf`로 올린다. 병합본에 MTP 헤드가 없으면 `--no-draft`가 필요하고, 그때는 B0도 `--no-draft`로 다시 재서 속도 조건을 맞춘다.
- 속도 측정: `python polystrata.py benchmark --model <name> --json <file>`. 짧은 프롬프트 1개와 긴 프롬프트 2개 (약 2,000, 8,000 토큰), 각 256 토큰 greedy. TTFT, prefill/decode tok/s, 전문가 캐시 적중률, 최대 VRAM/RAM을 낸다. 부팅 후 첫 실행은 디스크에서 모델을 읽으므로 **두 번 돌리고 두 번째를 쓴다**.

## llama.cpp 대체 경로 메모 (A5, F1을 못 할 때만)

- Qwen4 지원은 llama.cpp PR #33626부터. RTX 50 (sm_120)용 CUDA 12.8 이상 또는 13 Windows 빌드를 쓴다.
- `llama-server -m <shard1> --host 127.0.0.1 --port 8081 -c 8192` 에 학습본은 `--lora <adapter_gguf>`. Unsloth는 어댑터 GGUF와 llama.cpp의 perplexity가 0.14% 안에서 일치한다고 보고했다.
- 8GB에서는 MoE 전문가를 CPU로 내리는 옵션이 필요하다 (`--n-cpu-moe` 또는 `-ot`). 실제 빌드의 `--help`로 확인한다.

## 하지 말 것

베이스 모델 다운로드, `0.0.0.0` 공개, 학습·서버 동시 실행, `train/`·`contracts/`·`docs/` 수정 (status 제외), 엔진이 다른 결과끼리 정확도 차이 계산, git push.

## 보고 형식

`docs/status/antigravity.md`에 AGENTS.md의 형식으로 쓴다. G2에 필요한 내용: 실제 서버 실행 인자, thinking을 끈 필드, greedy 재현 확인, B0의 accuracy / valid_rate / 지연 p50·p95 / decode tok/s / 최대 VRAM. 오답 예시 5개 (label, prediction).
