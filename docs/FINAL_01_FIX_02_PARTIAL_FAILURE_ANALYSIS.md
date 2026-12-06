# 기존 상담 부분 응답 75건 분석

원본 제약·판정 계약 SHA-256 `3d890c786ab54673555366ea910fecc1176bdbacc63c0c3397eb0bc704b397ef`. 합성 신입생과 재학생은 각각 A0 확정 3학점으로 평가했다. 시작 단계 BASIC은 25/100, 부분 응답 75건을 재현했다. 기존 HYBRID 25/100은 과거 실제 호출과 비교했다. 수정 후 BASIC 25/100 (25.0%), HYBRID 25/100 (25.0%)이다. 기존 판정기를 그대로 실행했다.

집계 {'INFEASIBLE_CONSTRAINTS': 20, 'ELIGIBILITY_UNKNOWN': 30, 'ALLOCATION_EVIDENCE_MISSING': 15, 'STUDENT_PROFILE_INCOMPLETE': 10}. 네 범주 중 B 사용자·평가 입력 30건, D 공식 근거 부족 45건이 주된 원인이다. 구현 결함은 별도로 확인·수정했다. 기존 분반 자체를 잘못 누락시킨 조인은 이 기준 재현에서 관측되지 않았다.

| 유형 | 사례 수 | 기존 완전 성공 | 수정 후 BASIC | 수정 후 HYBRID |
| --- | ---: | ---: | ---: | ---: |
| graduation | 15 | 15 | 15 | 15 |
| roadmap | 20 | 0 | 0 | 0 |
| timetable | 20 | 0 | 0 | 0 |
| first_year | 10 | 0 | 0 | 0 |
| mileage | 15 | 0 | 0 | 0 |
| rag | 10 | 10 | 10 | 10 |
| combined | 10 | 0 | 0 | 0 |

| 사례 | 주원인 | 개별 실행 관측 |
| --- | --- | --- |
| LEG-016 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-017 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-018 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-019 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-020 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-021 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-022 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-023 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-024 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-025 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-026 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-027 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-028 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-029 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-030 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-031 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-032 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-033 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-034 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-035 | INFEASIBLE_CONSTRAINTS | 계획 기간과 검증된 학점 상한 안에서 남은 학점을 채울 수 없음. 기존 상태 PARTIAL_PLAN, 분반 0개, 계획 학점 용량 18. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-036 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-037 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 5개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-038 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-039 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 5개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-040 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-041 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-042 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 5개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-043 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-044 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 5개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-045 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-046 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-047 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 5개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-048 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-049 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 5개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-050 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-051 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-052 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 5개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-053 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-054 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 5개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-055 | ELIGIBILITY_UNKNOWN | 시간표 생성 성공. 분반별 자격 및 일정 근거 일부 미확인. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-056 | ELIGIBILITY_UNKNOWN | 신청 순서 생성 성공. 신입생 전용 자격·정원은 분반별 추가 확인 필요. 기존 상태 CONDITIONAL_STRATEGY, 분반 3개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-057 | ELIGIBILITY_UNKNOWN | 신청 순서 생성 성공. 신입생 전용 자격·정원은 분반별 추가 확인 필요. 기존 상태 CONDITIONAL_STRATEGY, 분반 4개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-058 | ELIGIBILITY_UNKNOWN | 신청 순서 생성 성공. 신입생 전용 자격·정원은 분반별 추가 확인 필요. 기존 상태 CONDITIONAL_STRATEGY, 분반 5개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-059 | ELIGIBILITY_UNKNOWN | 신청 순서 생성 성공. 신입생 전용 자격·정원은 분반별 추가 확인 필요. 기존 상태 CONDITIONAL_STRATEGY, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-060 | ELIGIBILITY_UNKNOWN | 신청 순서 생성 성공. 신입생 전용 자격·정원은 분반별 추가 확인 필요. 기존 상태 CONDITIONAL_STRATEGY, 분반 3개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-061 | ELIGIBILITY_UNKNOWN | 신청 순서 생성 성공. 신입생 전용 자격·정원은 분반별 추가 확인 필요. 기존 상태 CONDITIONAL_STRATEGY, 분반 4개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-062 | ELIGIBILITY_UNKNOWN | 신청 순서 생성 성공. 신입생 전용 자격·정원은 분반별 추가 확인 필요. 기존 상태 CONDITIONAL_STRATEGY, 분반 5개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-063 | ELIGIBILITY_UNKNOWN | 신청 순서 생성 성공. 신입생 전용 자격·정원은 분반별 추가 확인 필요. 기존 상태 CONDITIONAL_STRATEGY, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-064 | ELIGIBILITY_UNKNOWN | 신청 순서 생성 성공. 신입생 전용 자격·정원은 분반별 추가 확인 필요. 기존 상태 CONDITIONAL_STRATEGY, 분반 3개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-065 | ELIGIBILITY_UNKNOWN | 신청 순서 생성 성공. 신입생 전용 자격·정원은 분반별 추가 확인 필요. 기존 상태 CONDITIONAL_STRATEGY, 분반 4개. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-066 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 3개, 배분 36점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-067 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 4개, 배분 41점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-068 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 5개, 배분 42점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-069 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 6개, 배분 43점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-070 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 3개, 배분 36점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-071 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 4개, 배분 45점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-072 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 5개, 배분 46점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-073 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 6개, 배분 47점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-074 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 3개, 배분 36점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-075 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 4개, 배분 48점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-076 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 5개, 배분 50점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-077 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 6개, 배분 51점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-078 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 3개, 배분 36점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-079 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 4개, 배분 48점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-080 | ALLOCATION_EVIDENCE_MISSING | 공동 배분을 계산했으나 실제 선발·배정 결과를 확보하지 못함. 기존 상태 CONDITIONAL, 분반 5개, 배분 54점. 수정 후 BASIC/HYBRID PARTIAL/PARTIAL. |
| LEG-091 | STUDENT_PROFILE_INCOMPLETE | 최초 프로필에 목표 졸업 학기가 없음. 시간표 계산만으로 로드맵 요구를 충족하지 못함. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/FAILED. |
| LEG-092 | STUDENT_PROFILE_INCOMPLETE | 최초 프로필에 목표 졸업 학기가 없음. 시간표 계산만으로 로드맵 요구를 충족하지 못함. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/FAILED. |
| LEG-093 | STUDENT_PROFILE_INCOMPLETE | 최초 프로필에 목표 졸업 학기가 없음. 시간표 계산만으로 로드맵 요구를 충족하지 못함. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/FAILED. |
| LEG-094 | STUDENT_PROFILE_INCOMPLETE | 최초 프로필에 목표 졸업 학기가 없음. 시간표 계산만으로 로드맵 요구를 충족하지 못함. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/FAILED. |
| LEG-095 | STUDENT_PROFILE_INCOMPLETE | 최초 프로필에 목표 졸업 학기가 없음. 시간표 계산만으로 로드맵 요구를 충족하지 못함. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/FAILED. |
| LEG-096 | STUDENT_PROFILE_INCOMPLETE | 최초 프로필에 목표 졸업 학기가 없음. 시간표 계산만으로 로드맵 요구를 충족하지 못함. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/FAILED. |
| LEG-097 | STUDENT_PROFILE_INCOMPLETE | 최초 프로필에 목표 졸업 학기가 없음. 시간표 계산만으로 로드맵 요구를 충족하지 못함. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/FAILED. |
| LEG-098 | STUDENT_PROFILE_INCOMPLETE | 최초 프로필에 목표 졸업 학기가 없음. 시간표 계산만으로 로드맵 요구를 충족하지 못함. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/FAILED. |
| LEG-099 | STUDENT_PROFILE_INCOMPLETE | 최초 프로필에 목표 졸업 학기가 없음. 시간표 계산만으로 로드맵 요구를 충족하지 못함. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/FAILED. |
| LEG-100 | STUDENT_PROFILE_INCOMPLETE | 최초 프로필에 목표 졸업 학기가 없음. 시간표 계산만으로 로드맵 요구를 충족하지 못함. 기존 상태 CONDITIONAL_TIMETABLE, 분반 6개. 수정 후 BASIC/HYBRID PARTIAL/FAILED. |

입력·기대 조건·학생 상태·실제 도구 입력/출력 및 판정은 보호된 `partial-75.json`과 `legacy-before-detailed.json`·`legacy-after-detailed.json`에서 재검산할 수 있다. 조회와 저장은 합성 계정으로만 했다.
