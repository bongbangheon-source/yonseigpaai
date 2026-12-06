# 로컬 동일 입력 성능

동일 합성 프로필, 2026-2, 금요일 공강, 필수과목과 희망 12학점을 고정했다. 각 경로 10회를 교대로 실행했다. 프로필과 이수내역은 공유 조회이므로 하나의 측정으로 집계한다. 수강 자격과 경쟁 자료 구성도 기존 계산의 공유 묶음이다. 단계 시간에는 중첩이 있어 합산하지 않는다.

| 경로 | 단계 | p50 ms | p95 ms | p99 ms |
| --- | --- | ---: | ---: | ---: |
| balanced | alternatives | 1.1 | 1.6 | 1.6 |
| balanced | api | 527.5 | 623.5 | 650.7 |
| balanced | catalogue | 28.7 | 41.0 | 42.9 |
| balanced | cp_sat_model | 11.0 | 13.7 | 14.7 |
| balanced | eligibility_and_competition | 16.0 | 18.4 | 19.0 |
| balanced | history_rpc | 58.8 | 76.1 | 76.7 |
| balanced | joint_solve | 276.7 | 355.1 | 389.8 |
| balanced | maximum_usage | 29.8 | 36.7 | 39.2 |
| balanced | profile_and_confirmed_records | 20.4 | 43.2 | 47.0 |
| balanced | recency | 10.9 | 12.5 | 13.0 |
| balanced | verify | 9.4 | 13.7 | 16.0 |
| M11 | alternatives | 1.6 | 2.8 | 3.3 |
| M11 | api | 1528.6 | 1756.5 | 1774.9 |
| M11 | catalogue | 27.6 | 57.9 | 66.4 |
| M11 | cp_sat_model | 12.1 | 49.0 | 66.2 |
| M11 | eligibility_and_competition | 17.6 | 21.3 | 22.1 |
| M11 | history_rpc | 61.7 | 85.5 | 86.3 |
| M11 | joint_solve | 1119.3 | 1300.6 | 1322.7 |
| M11 | maximum_usage | 30.8 | 46.1 | 49.2 |
| M11 | profile_and_confirmed_records | 25.3 | 41.7 | 43.9 |
| M11 | recency | 11.8 | 14.4 | 15.0 |
| M11 | risk_curve | 127.2 | 157.7 | 168.0 |
| M11 | verify | 9.9 | 11.9 | 12.9 |
| recovery | api | 343.7 | 399.8 | 400.0 |
| recovery | catalogue | 24.1 | 28.2 | 28.3 |
| recovery | eligibility_and_competition | 0.2 | 0.2 | 0.2 |
| recovery | profile_and_confirmed_records | 21.6 | 43.8 | 44.0 |

동시 작업이 있던 첫 측정에서 균형형 p95 2313.6ms, M11 p95 4594.9ms였다. 표는 별도 평가 작업을 마친 뒤 같은 요청으로 재측정한 값이다. API 응답 p95 목표는 운영 참고값이다. 시간 제한 시 검산된 해만 반환하며 증명되지 않은 목표값을 표현하지 않는다. 측정은 실제 운영 트래픽에서 실행하지 않았다.

재현은 python -m scripts.benchmark_final03 <새-JSON>이다.
