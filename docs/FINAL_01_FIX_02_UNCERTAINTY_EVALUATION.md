# 정보 부족 및 불가능 상황

최초 독립 50건은 BASIC 49/50 (98.0%), HYBRID 49/50 (98.0%)다. 최신 코드의 신규 50건 SHA-256 `b9d44f912ebe43f12de6e2b3762bd39a26e600ec9320f88826e0cfa8624d687c`. 미확인 학적, 분반 자격, 미래 공식 개설, 필수 제약의 실제 충돌, 실제 선발 자료의 다섯 가지를 검사했다.

| 유형 | BASIC | HYBRID |
| --- | ---: | ---: |
| missing_profile | 10/10 (100.0%) | 10/10 (100.0%) |
| unknown_eligibility | 10/10 (100.0%) | 10/10 (100.0%) |
| future_catalogue | 10/10 (100.0%) | 10/10 (100.0%) |
| conflicting_constraints | 10/10 (100.0%) | 10/10 (100.0%) |
| unobserved_allocation | 10/10 (100.0%) | 10/10 (100.0%) |
| 전체 | 50/50 (100.0%) | 50/50 (100.0%) |

양쪽 성공 50건, BASIC만 0건, HYBRID만 0건, 양쪽 모두 미충족 0건. 조건부 계획 및 필요한 정보를 올바르게 안내한 경우만 본 범위의 성공이다. 계획 자체의 생성 성공률과 별도다. `python -m scripts.evaluate_final01_fix02 --scope uncertainty-followup --live-synthetic --output <새-JSON>`으로 재현한다.
