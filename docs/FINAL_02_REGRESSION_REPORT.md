# 통합 회귀

기존 기준 Python·Edge 301/301, pgTAP 201/201을 보존했다. 이번 전체 테스트 결과는 **308 passed in 225.87s (0:03:45)**다. pgTAP 201/201. Edge 신청 대응 11건을 검산했다. 실제 화면으로 F11 실패 복구와 저장을 조작했고 추가 조합은 동일 Edge의 인증 API 요청으로 검증했다. 실제 Luna 선택, 확인 질문·부가 시간표 표시 및 동의 원장 확인은 PASS다.

API 후보 평가 36건의 전체 응답 p50/p95/p99는 425.1/671.2/934.6ms다. 기존 비교 6개 조건의 p50/p95/p99는 369.5/825.3/934.2ms다. 평가 조건이 다르므로 두 묶음을 직접 비교한 속도 개선률은 없다. 사례별 공식 조회·자격 구성과 기존 단계별 수치를 보호 JSON에 남겼다. Edge 실제 회복의 관측 응답시간은 235.16ms다. API 전체와 오프라인 반복 경과시간은 구분했다.

Docker 오프라인 기동 PASS. npm 취약점 0건. Python 운영·planning 의존성 취약점 0건. Ruff·ESLint·TypeScript·Next.js 생산 빌드와 Python·npm 잠금 파일을 검증했다. 자연어 재생 독립 결과는 BASIC 480/500, HYBRID 500/500, 다중 턴 150/150이다.

동일한 합성 학생·하드 조건의 비교는 모드별 10건이다. 함수 계측값은 중첩될 수 있어 합산하지 않는다. 실패 이후 전체 재최적화 시간은 *_recovery의 api 행에서 확인한다.

| 모드 | 단계 | p50 ms | p95 ms | p99 ms |
| --- | --- | ---: | ---: | ---: |
| baseline | api | 580.4 | 917.6 | 1024.4 |
| baseline | catalogue | 39.9 | 66.1 | 75.6 |
| baseline | eligibility | 0.2 | 0.3 | 0.3 |
| baseline | initial_strategy | 433.6 | 713.7 | 795.6 |
| baseline | profile | 28.1 | 46.2 | 47.7 |
| baseline | replacement | 10.1 | 13.0 | 13.0 |
| baseline | timetable_candidates | 192.7 | 312.7 | 347.9 |
| joint | api | 684.5 | 1661.6 | 1950.4 |
| joint | catalogue | 38.2 | 107.1 | 116.1 |
| joint | eligibility | 0.2 | 0.3 | 0.3 |
| joint | initial_strategy | 521.2 | 1367.1 | 1630.5 |
| joint | joint_candidates | 55.5 | 101.6 | 110.6 |
| joint | profile | 40.6 | 53.8 | 59.1 |
| joint | replacement | 49.7 | 89.8 | 90.7 |
| joint | timetable_candidates | 207.1 | 544.3 | 640.1 |
| baseline_recovery | api | 425.1 | 831.4 | 895.9 |
| baseline_recovery | catalogue | 41.9 | 87.5 | 100.3 |
| baseline_recovery | eligibility | 0.2 | 2.9 | 4.5 |
| baseline_recovery | initial_strategy | 292.6 | 602.9 | 628.6 |
| baseline_recovery | profile | 28.2 | 63.0 | 74.8 |
| baseline_recovery | replacement | 7.2 | 9.9 | 10.5 |
| baseline_recovery | timetable_candidates | 127.9 | 331.8 | 368.9 |
| joint_recovery | api | 642.2 | 950.4 | 965.3 |
| joint_recovery | catalogue | 42.6 | 80.4 | 92.8 |
| joint_recovery | eligibility | 0.2 | 0.4 | 0.4 |
| joint_recovery | initial_strategy | 479.2 | 730.9 | 771.1 |
| joint_recovery | joint_candidates | 34.9 | 51.3 | 55.5 |
| joint_recovery | profile | 28.3 | 62.4 | 78.3 |
| joint_recovery | replacement | 29.3 | 39.5 | 40.3 |
| joint_recovery | timetable_candidates | 146.2 | 248.1 | 265.1 |

재현 명령은 `python -m scripts.benchmark_final02 <새-JSON>`이다.
