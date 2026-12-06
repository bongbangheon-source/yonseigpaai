# FINAL 09 FIX 보호 파일

작업 시작 시점과 최종 파일 해시를 비교했다. 경로별 SHA-256 쌍은 `artifacts/private/final09-fix/protected-hashes.json`에 있다. 보호 범위에서 내용이 달라진 파일은 1개다.

- `apps/api/integrated_agent.py`

하위 저장 draft를 표시할 때 기존 최상위 저장 금지·가정 요청과 같은 제약을 적용하도록 Agent 응답 조립 코드를 최소 변경했다. DB·Storage 정책·인증·계산 엔진·마이그레이션·잠금 파일·배포 설정은 이번 변경 목록에 포함되지 않는다.
