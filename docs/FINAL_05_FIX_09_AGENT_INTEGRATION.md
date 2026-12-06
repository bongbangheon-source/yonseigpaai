# FINAL 05 FIX 09 · BASIC 도구 연결

## BASIC 연결

기존 계획, 적용 조건, 대안 생성 및 조건 변경, 저장한 버전 비교, 채택·복원을 별도 경로로 처리한다. 조건 조회는 저장된 활성 버전의 조건을 그대로 반환하며 새 탐색을 실행하지 않는다. 상담에서 변경 결과와 검산한 대안을 보여 주며 DB에서 직접 채택하지 않는다. UI에서 선택·복원 확인을 받는다.

실제 통합 검증에서 외부 생성형 호출은 0회다.

[라우팅](../apps/api/agent_intents.py) · [도구](../apps/api/agent_tools.py) · [소유자 API 검증](../scripts/verify_final05_runtime.py)
