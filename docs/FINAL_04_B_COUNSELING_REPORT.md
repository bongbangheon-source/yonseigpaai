# FINAL-04-B · BASIC 학업 상담

합성 학생을 전용 개발 DB에 만든 뒤 인증 HTTP로 신규 질의 100개를 실행했다. 규칙 출처, 학점 산술, 목표 GPA, 과목 조회, 공식 범위 밖 응답과 실행 도구를 검증했다. ‘앞으로 N학점’ 유형의 추가 학점을 처리하도록 수정한 뒤 동일 평가를 재실행했다.

| 유형 | 일치 | 전체 |
|---|---:|---:|
| credit_goal | 36 | 36 |
| rules | 12 | 12 |
| unavailable | 16 | 16 |
| graduation | 8 | 8 |
| course | 12 | 12 |
| credit | 16 | 16 |

신규 Luna 호출은 0회다. 기존 HYBRID_OPENAI 계약은 회귀를 통해 보호했다. 이번 BASIC 평가가 모든 복합·다중 턴 요청과 실제 자격 조건을 대표하지는 않는다.

[agent_tools.py](../apps/api/agent_tools.py) · [academic_chat.py](../apps/api/academic_chat.py) · [evaluate_final04b_counseling.py](../scripts/evaluate_final04b_counseling.py)
