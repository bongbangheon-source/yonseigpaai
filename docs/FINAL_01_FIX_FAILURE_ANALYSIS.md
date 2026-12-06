# FINAL-01-FIX 기존 실패 분석

기준 커밋 `2ff4f24`에서 원본 해시 `014d65f49b91b96094cbe9bd592e2ecee9d26c884904d936d59ef210fe34d6be`의 469/500과 다중 턴 140/150을 재현했다. 기존 기대값을 보존했다. BASIC 파서의 일반 규칙을 수정한 후 전체 500/500, 다중 턴 150/150을 확인했다. 이 결과는 수정에 사용한 회귀 자료에서 얻었다.

실패는 네 종류다. 누적 평점 표기의 인식 10건, 신청 경쟁 근거 조회 10건, 캠퍼스 제한 해제 문맥 보존 10건, 공식 대기 순번 질의 1건이다. 모두 BASIC에서 처리할 수 있어 실제 Luna 호출을 하지 않았다. 신규 단위 검증은 누적 평점 표기, 과거 경쟁, 공식 대기 안내, 제한 해제 후 다른 필수 조건 보존을 각각 검사한다.

| ID | 수정 | 기존 분류 | 수정 후 분류 | 결과 |
| --- | --- | --- | --- | --- |
| F01-001 | 누적 평점의 표기 변형을 학점 조회로 인식 | unknown | credit | PASS |
| F01-009 | 학정번호 우선 분류보다 과거 신청 경쟁 조회를 인식 | course | mileage_history | PASS |
| F01-036 | 캠퍼스의 제한 해제에서 이전 신청 전략을 유지 | unknown | mileage_strategy | PASS |
| F01-051 | 누적 평점의 표기 변형을 학점 조회로 인식 | unknown | credit | PASS |
| F01-059 | 학정번호 우선 분류보다 과거 신청 경쟁 조회를 인식 | course | mileage_history | PASS |
| F01-086 | 캠퍼스의 제한 해제에서 이전 신청 전략을 유지 | unknown | mileage_strategy | PASS |
| F01-101 | 누적 평점의 표기 변형을 학점 조회로 인식 | unknown | credit | PASS |
| F01-109 | 학정번호 우선 분류보다 과거 신청 경쟁 조회를 인식 | course | mileage_history | PASS |
| F01-136 | 캠퍼스의 제한 해제에서 이전 신청 전략을 유지 | unknown | mileage_strategy | PASS |
| F01-151 | 누적 평점의 표기 변형을 학점 조회로 인식 | unknown | credit | PASS |
| F01-159 | 학정번호 우선 분류보다 과거 신청 경쟁 조회를 인식 | course | mileage_history | PASS |
| F01-186 | 캠퍼스의 제한 해제에서 이전 신청 전략을 유지 | unknown | mileage_strategy | PASS |
| F01-201 | 누적 평점의 표기 변형을 학점 조회로 인식 | unknown | credit | PASS |
| F01-209 | 학정번호 우선 분류보다 과거 신청 경쟁 조회를 인식 | course | mileage_history | PASS |
| F01-236 | 캠퍼스의 제한 해제에서 이전 신청 전략을 유지 | unknown | mileage_strategy | PASS |
| F01-251 | 누적 평점의 표기 변형을 학점 조회로 인식 | unknown | credit | PASS |
| F01-259 | 학정번호 우선 분류보다 과거 신청 경쟁 조회를 인식 | course | mileage_history | PASS |
| F01-286 | 캠퍼스의 제한 해제에서 이전 신청 전략을 유지 | unknown | mileage_strategy | PASS |
| F01-301 | 누적 평점의 표기 변형을 학점 조회로 인식 | unknown | credit | PASS |
| F01-309 | 학정번호 우선 분류보다 과거 신청 경쟁 조회를 인식 | course | mileage_history | PASS |
| F01-315 | 공식 대기 순번 질의를 신청 순서 작성과 분리 | freshman | registration | PASS |
| F01-336 | 캠퍼스의 제한 해제에서 이전 신청 전략을 유지 | unknown | mileage_strategy | PASS |
| F01-351 | 누적 평점의 표기 변형을 학점 조회로 인식 | unknown | credit | PASS |
| F01-359 | 학정번호 우선 분류보다 과거 신청 경쟁 조회를 인식 | course | mileage_history | PASS |
| F01-386 | 캠퍼스의 제한 해제에서 이전 신청 전략을 유지 | unknown | mileage_strategy | PASS |
| F01-401 | 누적 평점의 표기 변형을 학점 조회로 인식 | unknown | credit | PASS |
| F01-409 | 학정번호 우선 분류보다 과거 신청 경쟁 조회를 인식 | course | mileage_history | PASS |
| F01-436 | 캠퍼스의 제한 해제에서 이전 신청 전략을 유지 | unknown | mileage_strategy | PASS |
| F01-451 | 누적 평점의 표기 변형을 학점 조회로 인식 | unknown | credit | PASS |
| F01-459 | 학정번호 우선 분류보다 과거 신청 경쟁 조회를 인식 | course | mileage_history | PASS |
| F01-486 | 캠퍼스의 제한 해제에서 이전 신청 전략을 유지 | unknown | mileage_strategy | PASS |

사례별 원문, 초기 상태, 기대값, 수정 전후 파싱 값과 실패 항목은 로컬 `artifacts/private/final01-fix/failures-detailed.json`에 있다. 분류 평가는 파서·타입 상태 수준이다. 각 실패의 실제 학사 도구 실행은 당시 500건 범위에 없었다.
