# PRE-FINAL-02 상담 평가 계약

기준 커밋 8798013. 기존 상담 평가기와 25/100 완전 성공률을 그대로 보존했다. LEG-091~100의 최초 BASIC과 저장된 실제 Luna 결정·도구 기록을 대조했다. 기존 HYBRID 판정 FAILED 10건은 모두 목표 졸업 학기가 없는 정상 확인 질문이었다. 기존 기록 중 9건에서는 별개로 상태 롤백이 발생해 명시한 13~21학점이 기존 12학점으로 돌아갔다.

독립 검산을 통과한 복합 상담에서 목표 졸업 학기만 누락된 경우 요청 초안을 보존한다. 실제 계획 생성이나 저장은 완료되지 않은 상태다. 확인 질문과 검산된 시간표를 부가 결과로 제공한다. 진단 도구 실행은 작업 추적에서 확인한다.

새 평가 계약은 PLAN_COMPLETE, PLAN_CONDITIONAL, NEEDS_INFORMATION, INFEASIBLE, DATA_UNAVAILABLE, EXECUTION_FAILED를 구분한다. 보존된 실제 Luna 결정만 재생하고 인증된 로컬 API와 새 결정론적 코드를 실제 실행했다. OpenAI 추가 호출 0건. 적절한 확인 질문 10/10, 상태 손상 0건, 실행 오류 0건이다.

| 사례 | 기존 판정 | 응답 | 목표 학점 기존/수정 후 | 새 판정 |
| --- | --- | --- | ---: | --- |
| LEG-091 | FAILED | INSUFFICIENT_EVIDENCE | 12/12 | NEEDS_INFORMATION |
| LEG-092 | FAILED | INSUFFICIENT_EVIDENCE | 12/13 | NEEDS_INFORMATION |
| LEG-093 | FAILED | INSUFFICIENT_EVIDENCE | 12/14 | NEEDS_INFORMATION |
| LEG-094 | FAILED | INSUFFICIENT_EVIDENCE | 12/15 | NEEDS_INFORMATION |
| LEG-095 | FAILED | INSUFFICIENT_EVIDENCE | 12/16 | NEEDS_INFORMATION |
| LEG-096 | FAILED | INSUFFICIENT_EVIDENCE | 12/17 | NEEDS_INFORMATION |
| LEG-097 | FAILED | INSUFFICIENT_EVIDENCE | 12/18 | NEEDS_INFORMATION |
| LEG-098 | FAILED | INSUFFICIENT_EVIDENCE | 12/19 | NEEDS_INFORMATION |
| LEG-099 | FAILED | INSUFFICIENT_EVIDENCE | 12/20 | NEEDS_INFORMATION |
| LEG-100 | FAILED | INSUFFICIENT_EVIDENCE | 12/21 | NEEDS_INFORMATION |

Edge에서 동의한 Luna 해석 후 목표 졸업 학기 확인 질문, 목요일 공강 시간표 및 새 15학점 조건을 확인했다. 사례별 조건·도구·확인 질문과 원본 해시는 `artifacts/private/final02/legacy-replay.json`에 있다.
