# 공통 환경 일괄 배정과 복구 비교

서로 다른 60조건을 공식 분반 조회에서 구성했다. 실행 가능 48조건, 불가능 12조건이다. 실행 가능 조건의 고유 후보 집합은 8개다. 지원 조건에 가상의 학생 학적, 정규학기, 목표, 공강·시간·캠퍼스, 우선 전공·고학년 목표, 필수·제외, 확보, 일부 사용 예산을 적용했다. 불가능한 목표를 다른 학점으로 바꾸어 배분 성공으로 처리하지 않았다.

개발 100회 seed 1427, 선정 1,000회 79531, 최종 5,000회 826179, 독립 seed 5,000회 576341을 실행했다. 동일 사례의 모든 전략은 같은 가상 경쟁자와 공식 정원 경계, 동점 환경, 후속 가용성 드로우를 사용했다. 전략별 미래 정보 접근은 없다. 동일 배분은 동일 행동으로 묶었다. 한 사례의 반복은 다른 학생을 추가 관측한 것이 아니다.

시뮬레이션 복구는 검산된 후보 풀과 확보한 분반을 고정한 부분집합에서 이루어진다. 실제 API 복구는 기존 시간표 솔버를 다시 실행한다. 후속 신청이 가능하다는 합성 가정의 비교이며 실제 잔여석을 추정하지 않는다. 확보 분반 제거·후보 제약 위반 0건을 전수 검사했다.

| 공식 분반 기반 조건 | 종료 | 실제 솔버 후보 | D73 최대 | 하드 최대 |
| --- | --- | ---: | ---: | ---: |
| 2026-1/12/standard | OPTIMAL | 54 | 48 | 48 |
| 2026-1/12/third | OPTIMAL | 65 | 48 | 48 |
| 2026-1/12/senior | OPTIMAL | 65 | 48 | 48 |
| 2026-1/12/early | OPTIMAL | 42 | 48 | 60 |
| 2026-1/12/double | OPTIMAL | 65 | 48 | 48 |
| 2026-1/12/minor | OPTIMAL | 65 | 48 | 48 |
| 2026-1/12/retake | INFEASIBLE | 60 | None | None |
| 2026-1/12/held | OPTIMAL | 65 | 36 | 36 |
| 2026-1/12/partial | OPTIMAL | 28 | 36 | 36 |
| 2026-1/12/infeasible | INFEASIBLE | 11 | None | None |
| 2026-1/15/standard | OPTIMAL | 54 | 60 | 60 |
| 2026-1/15/third | OPTIMAL | 65 | 60 | 60 |
| 2026-1/15/senior | OPTIMAL | 65 | 60 | 60 |
| 2026-1/15/early | OPTIMAL | 42 | 60 | 72 |
| 2026-1/15/double | OPTIMAL | 65 | 60 | 60 |
| 2026-1/15/minor | OPTIMAL | 65 | 60 | 60 |
| 2026-1/15/retake | INFEASIBLE | 60 | None | None |
| 2026-1/15/held | OPTIMAL | 65 | 48 | 48 |
| 2026-1/15/partial | OPTIMAL | 28 | 36 | 36 |
| 2026-1/15/infeasible | INFEASIBLE | 11 | None | None |
| 2026-1/18/standard | OPTIMAL | 54 | 72 | 72 |
| 2026-1/18/third | OPTIMAL | 65 | 72 | 72 |
| 2026-1/18/senior | OPTIMAL | 65 | 72 | 72 |
| 2026-1/18/early | OPTIMAL | 42 | 72 | 72 |
| 2026-1/18/double | OPTIMAL | 65 | 72 | 72 |
| 2026-1/18/minor | OPTIMAL | 65 | 72 | 72 |
| 2026-1/18/retake | INFEASIBLE | 60 | None | None |
| 2026-1/18/held | OPTIMAL | 65 | 60 | 60 |
| 2026-1/18/partial | OPTIMAL | 28 | 36 | 36 |
| 2026-1/18/infeasible | INFEASIBLE | 11 | None | None |
| 2026-2/12/standard | OPTIMAL | 49 | 48 | 48 |
| 2026-2/12/third | OPTIMAL | 60 | 48 | 48 |
| 2026-2/12/senior | OPTIMAL | 60 | 48 | 48 |
| 2026-2/12/early | OPTIMAL | 40 | 48 | 60 |
| 2026-2/12/double | OPTIMAL | 60 | 48 | 48 |
| 2026-2/12/minor | OPTIMAL | 60 | 48 | 48 |
| 2026-2/12/retake | INFEASIBLE | 55 | None | None |
| 2026-2/12/held | OPTIMAL | 60 | 36 | 36 |
| 2026-2/12/partial | OPTIMAL | 29 | 36 | 36 |
| 2026-2/12/infeasible | INFEASIBLE | 6 | None | None |
| 2026-2/15/standard | OPTIMAL | 49 | 60 | 60 |
| 2026-2/15/third | OPTIMAL | 60 | 60 | 60 |
| 2026-2/15/senior | OPTIMAL | 60 | 60 | 60 |
| 2026-2/15/early | OPTIMAL | 40 | 60 | 72 |
| 2026-2/15/double | OPTIMAL | 60 | 60 | 60 |
| 2026-2/15/minor | OPTIMAL | 60 | 60 | 60 |
| 2026-2/15/retake | INFEASIBLE | 55 | None | None |
| 2026-2/15/held | OPTIMAL | 60 | 48 | 48 |
| 2026-2/15/partial | OPTIMAL | 29 | 36 | 36 |
| 2026-2/15/infeasible | INFEASIBLE | 6 | None | None |
| 2026-2/18/standard | OPTIMAL | 49 | 72 | 72 |
| 2026-2/18/third | OPTIMAL | 60 | 72 | 72 |
| 2026-2/18/senior | OPTIMAL | 60 | 72 | 72 |
| 2026-2/18/early | OPTIMAL | 40 | 72 | 72 |
| 2026-2/18/double | OPTIMAL | 60 | 72 | 72 |
| 2026-2/18/minor | OPTIMAL | 60 | 72 | 72 |
| 2026-2/18/retake | INFEASIBLE | 55 | None | None |
| 2026-2/18/held | OPTIMAL | 60 | 60 | 60 |
| 2026-2/18/partial | OPTIMAL | 29 | 36 | 36 |
| 2026-2/18/infeasible | INFEASIBLE | 6 | None | None |

사례별 점수, 일괄 배정 결과와 복구 행동 예시 및 해시는 보호된 JSON에 있다. 소문제 전수 검산 40건은 완전 합성이다.
