# FINAL 06-01 · Agent 구조 및 연결 현황

| 기능 | 기존 호출 | 권한·근거 | 화면과 보강 대상 |
|---|---|---|---|
| 학적·GPA | Agent snapshot과 학점 계산 | JWT·RLS, 확정 학적 | 학사 화면. GPA 적용 범위 및 비교 연결 |
| 졸업 진단 | audit_graduation, audit_snapshot | JWT·RLS, A13 | 학사 화면. 확인된 규칙 범위 표시 |
| 과목 검색·추천 | search_courses, rank_courses | 공식 카탈로그와 학생 JWT | 과목·추천 탭. 관심 분야 근거 연결 |
| 로드맵 | generate/refine 및 소유자 계획 API | 기본 1안, 독립 검산 및 DB 증명 | 로드맵 패널. Agent는 미리보기와 선택 안내 |
| 시간표 | generate_timetable 및 기존 연결 API | 실제 분반, 시간·자격 독립 검산 | 시간표 패널. Agent에 명시적 연결 추가 |
| 신청 전략 | determine_registration_type, registration_strategy | 공식 신청 유형·이력, 가상 배정 | 개인 전략 화면. 실신청은 사용자 수행 |
| 공식 RAG | search_academic_knowledge | 적용 학번과 승인 공식 출처 | BASIC 인용. 문서와 도구 권한 분리 |
| Provider | agent_provider, openai_hybrid, local_llm | BASIC 기본 및 D82 Luna 계약 | 모의 평가와 실제 외부 실행 범위 구분 |

## 순서와 변경 경계

1. Agent 의도에서 정보 요청, 계획 변경 및 도구 간 명시적 연결을 구분한다. 로드맵 조건 파서를 재사용한다.
2. 기존 실행 그래프에서 읽기·계산·검산을 연결한다. 실패한 선행 작업이 필요한 후속 도구만 멈춘다.
3. 학사 계산기, RAG, 로드맵, 시간표 및 전략은 기존 구현을 호출한다. UI는 실제 실행 과정과 검산한 대안을 표시한다.
4. Provider 계약은 모의 사례로 검증한다. 고정 평가, 로컬 API·Edge, 격리 DB와 보호 학적 반복은 각각 실행한다.

저장·채택은 기존 명시 동작과 DB 증명을 사용한다. 도구 목록은 등록된 읽기·계산·검산 기능으로 구성했다.

[Agent](../apps/api/agent.py) · [실행 그래프](../apps/api/agent_workflow.py) · [도구](../apps/api/agent_tools.py) · [API 계약](INTEGRATED_AGENT_API.md)
