# 동적 신청 시뮬레이션

공식 카탈로그 2학기, 3개 목표 학점 및 6개 입력 조건으로 총 36개를 검산했다. 목표 도달 가능한 후보는 20조건, 그 외 16조건이다. 최초 후보 분반 집합을 학기별로 비교하면 고유 집합은 11개다. 동일 시간표가 재등장해도 요청 제한과 확보·실패 입력은 별도로 유지했다. 2026-1 15·18학점의 정확한 최소 학점 검사에서 12조건 모두 INFEASIBLE이었다. 해당 로컬 공식 후보와 확인된 자격 범위의 결론이다.

각 조건 개발 100회(기준 seed 512), 선정 1,000회(94127), 최종 5,000회(73198463), 별도 5,000회(901735)다. 사례 순번을 seed에 더했다. 신청 지연·비용, 공통 경쟁강도, 과목별 변동과 인기 분반 동시 조기 마감으로 가상 마지막 자리 시점을 만들었다. 동일 시나리오와 동일 난수의 마감 및 소요시간을 모든 전략에 적용했다. 전략에 전달한 관측 상태는 확보·실패·시도 가능한 후보뿐이다. 과거 마일리지 정원비는 공개 과거 근거이며 실제 신입생 확률로 해석하지 않는다.

시간표 재계산 시 확보 분반은 보존한다. 최종 확보 조합이 적어도 하나의 독립 검산 후보에 포함되는지 전수 검사했다. 미달 필수와 학점은 최종 성과에 반영한다. 별도 완전 합성 단위 실험은 대체 분반의 미래 마감 미노출, 성공 보존, 고정 순서와 동적 결과 차이를 재현했다.

| 조건 | 기준 계획 학점 | 목표 실현 | 후보 수 | 고유 행동 전략 |
| --- | ---: | --- | ---: | ---: |
| 2026-1/12/baseline | 12.0 | TARGET_FOUND | 12 | 6 |
| 2026-1/12/campus | 12.0 | TARGET_FOUND | 12 | 6 |
| 2026-1/12/free_day | 12.0 | TARGET_FOUND | 12 | 7 |
| 2026-1/12/afternoon | 12.0 | TARGET_FOUND | 4 | 5 |
| 2026-1/12/preferred | 12.0 | TARGET_FOUND | 12 | 6 |
| 2026-1/12/held_failure | 12.0 | TARGET_FOUND | 9 | 6 |
| 2026-1/15/baseline | 12.0 | INFEASIBLE | 12 | 6 |
| 2026-1/15/campus | 12.0 | INFEASIBLE | 12 | 6 |
| 2026-1/15/free_day | 12.0 | INFEASIBLE | 12 | 7 |
| 2026-1/15/afternoon | 12.0 | INFEASIBLE | 4 | 5 |
| 2026-1/15/preferred | 12.0 | INFEASIBLE | 12 | 6 |
| 2026-1/15/held_failure | 12.0 | INFEASIBLE | 9 | 6 |
| 2026-1/18/baseline | 12.0 | INFEASIBLE | 12 | 6 |
| 2026-1/18/campus | 12.0 | INFEASIBLE | 12 | 6 |
| 2026-1/18/free_day | 12.0 | INFEASIBLE | 12 | 7 |
| 2026-1/18/afternoon | 12.0 | INFEASIBLE | 4 | 5 |
| 2026-1/18/preferred | 12.0 | INFEASIBLE | 12 | 6 |
| 2026-1/18/held_failure | 12.0 | INFEASIBLE | 9 | 6 |
| 2026-2/12/baseline | 12.0 | TARGET_FOUND | 12 | 5 |
| 2026-2/12/campus | 12.0 | TARGET_FOUND | 10 | 6 |
| 2026-2/12/free_day | 12.0 | TARGET_FOUND | 11 | 6 |
| 2026-2/12/afternoon | 12.0 | TARGET_FOUND | 5 | 5 |
| 2026-2/12/preferred | 12.0 | TARGET_FOUND | 12 | 6 |
| 2026-2/12/held_failure | 12.0 | TARGET_FOUND | 10 | 8 |
| 2026-2/15/baseline | 15.0 | TARGET_FOUND | 11 | 7 |
| 2026-2/15/campus | 15.0 | TARGET_FOUND | 10 | 7 |
| 2026-2/15/free_day | 15.0 | TARGET_FOUND | 10 | 7 |
| 2026-2/15/afternoon | 15.0 | TARGET_FOUND | 5 | 7 |
| 2026-2/15/preferred | 15.0 | TARGET_FOUND | 12 | 9 |
| 2026-2/15/held_failure | 15.0 | TARGET_FOUND | 10 | 8 |
| 2026-2/18/baseline | 18.0 | TARGET_FOUND | 10 | 7 |
| 2026-2/18/campus | 15.0 | INFEASIBLE | 10 | 7 |
| 2026-2/18/free_day | 15.0 | INFEASIBLE | 10 | 7 |
| 2026-2/18/afternoon | 15.0 | INFEASIBLE | 5 | 7 |
| 2026-2/18/preferred | 18.0 | TARGET_FOUND | 10 | 9 |
| 2026-2/18/held_failure | 15.0 | INFEASIBLE | 10 | 8 |

반복 실행 순수 경과시간은 development 1.27초, selection 18.71초, final 166.81초, stability 163.94초다. 사례별 seed·처음 신청 행동·실패 후 대체 행동·전체 행동 해시가 JSON에 있다.
