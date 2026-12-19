# Claude status

## 2026-12-20 C0 DONE
- 한 일: 공식 문서 3종 검토, 하루 범위 설계, 디렉토리 구조, README.md, AGENTS.md, CLAUDE.md, .gitignore, docs/PLAN.md, docs/TASKS.md, docs/INTERFACE.md, contracts/, handoff 문서 2개. `git init` (커밋 없음).
- 검증: `contracts/run_manifest.schema.json`을 jsonschema 4.x (Draft 2020-12)로 검사. 예시 manifest 통과. 절대 경로, 역슬래시 경로, 필드 누락은 거부. `merged_gguf: null` 허용. 샘플 JSONL이 I2 규칙 (역할 순서, label ∈ labels, system 동일, assistant == label)을 만족.
- 환경 확인: RTX 5060 Laptop 8151 MiB, 드라이버 592.01, C: 여유 402GB, Python 3.12.10, WSL Ubuntu 없음 (docker-desktop만).
- 다음 / 막힌 점: 모델 다운로드 위치를 찾지 못함 (HF 캐시, 사용자 폴더, D:, E:에 `*qwen4*` 없음). 사용자가 `configs/local.env`를 채워야 X2, A1이 시작된다.
