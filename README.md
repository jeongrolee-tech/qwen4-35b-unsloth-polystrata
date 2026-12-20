# qwen4-35b-unsloth-polystrata

Qwen4-35B-A3B 4bit GGUF (`UD-Q4_K_XL`)에 Unsloth로 LoRA를 학습하고, PolyStrata로 로컬 API 서버를 띄워, 같은 평가셋에서 학습 전후 성능을 비교하는 하루짜리 실험이다.

> 상태: 서빙과 베이스라인(B0) 평가 완료, 학습은 스모크 전. 리뷰는 `docs/REVIEW.md`, 진행 상황은 `docs/status/`에 있다.

## 흐름

```
PolyAI/banking77 ─► train/prepare_data.py ─► data/processed/{labels.json, train.jsonl, eval.jsonl}
                                                  │                          │
베이스 GGUF (configs/local.env)                    ▼                          │
   ├─► train/ (Unsloth GGUF LoRA) ─► artifacts/runs/<run_id>/                │
   │                                 adapter, adapter_gguf, merged_gguf,     │
   │                                 manifest.json                           │
   │                                        │ merged_gguf                     │
   └─► serve/ (PolyStrata, 127.0.0.1:8080/v1) ◄┘                              │
                    │                                                         │
                 bench/eval.py ◄──────────────────────────────────────────────┘
                    └─► results/<eval_id>/ ─► bench/compare.py ─► results/COMPARE.md
```

- **과제**: banking77 의도 분류 (77 라벨). 정답이 라벨 하나라 정확도(정확 일치)로 전후를 비교한다.
- **학습**: attention + Gated DeltaNet LoRA (r=16). 전문가(expert)는 고정. `offload_layers="auto"`로 8GB VRAM + 32GB RAM에 맞춘다.
- **서빙**: PolyStrata `strata-poly`. PolyStrata는 LoRA 로딩을 문서화하지 않아서, 학습본은 같은 quant로 병합한 GGUF로 올린다. 그게 안 되면 llama.cpp `--lora`로 베이스와 학습본을 둘 다 돌린다.
- **학습이 로컬에서 안 되면**: Kaggle T4 x2에서 같은 `UD-Q4_K_XL`로 학습한다. Colab 무료 T4는 2비트 quant만 들어가서 로컬 모델과 맞지 않는다.

설계 근거와 호환성 검토는 [docs/PLAN.md](docs/PLAN.md)에 있다.

## 하드웨어

Windows 11, RTX 5060 Laptop 8GB, RAM 32GB. 학습과 서버를 동시에 돌릴 수 없어서 GPU 작업은 하나씩 한다 ([AGENTS.md](AGENTS.md) GPU 락).

## 디렉토리

```
.
├── AGENTS.md            모든 에이전트 공통 규칙 (먼저 읽기)
├── CLAUDE.md            Claude Code용, AGENTS.md를 불러온다
├── configs/             local.env.example (모델 경로), train.yaml, serve 설정
├── contracts/           학습↔추론 계약: manifest 스키마, 샘플 데이터
├── data/processed/      labels.json, train.jsonl, eval.jsonl
├── train/               Unsloth 학습, 내보내기 (Codex)
├── serve/               PolyStrata / llama.cpp 서버 스크립트 (Antigravity)
├── bench/               평가, 속도 측정, 비교 리포트 (Antigravity)
├── results/             평가 결과, COMPARE.md
├── artifacts/runs/      학습 산출물 (git 제외)
├── third_party/         PolyStrata, llama.cpp 설치 (git 제외)
└── docs/
    ├── PLAN.md          호환성 검토, 설계 결정, 일정, 리스크
    ├── TASKS.md         에이전트별 작업, 담당 파일, 검증
    ├── INTERFACE.md     학습↔추론 인터페이스
    ├── REVIEW.md        코드 리뷰 (발견 사항, 게이트 판정, 실행 순서)
    ├── claude-code-journal.md  결정·이슈·변경 이유 일지 (회고, 면접 준비용)
    ├── handoff/         Codex, Antigravity 작업 지시문
    └── status/          에이전트별 진행 로그
```

## 시작하기

1. 모델 다운로드가 끝나면 `configs/local.env.example`을 `configs/local.env`로 복사하고 `QWEN4_GGUF_DIR`을 채운다.
2. Codex에 `docs/handoff/codex.md`, Antigravity에 `docs/handoff/antigravity.md`를 전달한다.
3. 실행 명령은 구현이 끝나면 여기에 추가한다.

## 에이전트 역할

| 에이전트 | 역할 |
|---|---|
| Claude Code | 설계, 문서, 인터페이스, 코드 리뷰 (게이트 G1~G4) |
| Codex | Unsloth 학습 파이프라인 (`train/`) |
| Antigravity | PolyStrata 서빙과 벤치마크 (`serve/`, `bench/`) |

## 참고 문서

- [Unsloth: GGUF training](https://unsloth.ai/docs/get-started/fine-tuning-llms-guide/gguf-training)
- [Unsloth: Qwen4 train](https://unsloth.ai/docs/models/qwen4/train)
- [PolyStrata: Qwen4](https://github.com/simplexai-labs/PolyStrata/blob/main/docs/models/qwen4.md)
- [banking77 (CC BY 4.0)](https://huggingface.co/datasets/PolyAI/banking77)
