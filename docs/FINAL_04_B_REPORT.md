# FINAL-04-B · GPA·졸업 진단·학기별 로드맵

**PARTIAL · 2026-12-05 KST**

A13 원본과 적용본, B01·B02를 실제 로컬에서 다시 검산했다. 기존 개발 DB에서 공식 590분반, 정상 개설 575, 폐강 15, 검증된 필수 선수 규칙 3건을 대조했다. GPA 목표와 재수강, 복합 선수조건, 목표 학기 가능성 및 계획의 시간표 연결을 보완했다. 공식 자료에 의존하는 졸업 확정 및 일부 편입·선수 과목 판정은 미확인으로 남았다.

## 비교 결과

| 검증 항목 | 기존 | 개선 후 | 판정 |
|---|---:|---:|---|
| A13 원본 시트·졸업 유형·규칙 묶음 | 21·11·19 | 21·11·19 | 공식 게시본 및 개발 DB 대조 |
| B02 학기별 GPA | 5/5 | 5/5 | 독립 일치 |
| B02 누적 신청·취득·GPA | 3/3 | 3/3 | 독립 일치 |
| B01 일치·불일치·미검증·해당 없음 | 18·0·31·2 | 18·0·31·2 | 미검증 31개 개별 기록 |
| GPA 가중치·제외 신규 독립 평가 | UNKNOWN | 162/162 | 합성 |
| 재수강 신규 평가 | UNKNOWN | 64/64 | 합성 |
| 인정 학점 신규 평가 | UNKNOWN | 20/20 | 합성 |
| 교차인정·대체 | 기존 A13 | 기존 경계 회귀 통과 | 신규 공식 개별 검증 분모 미확보 |
| 학사 계산 신규 평가 | UNKNOWN | 300/300 | 54개 공식 규칙·합성 이력 포함 |
| 신규 로드맵·전수 최적성 | 단일 코드 중심 | 200/200 | 합성 200문제 |
| 로드맵 가능·불가능 | UNKNOWN | 164·36 | 소규모 독립 전수 |
| 공식 기반 학생 완전 졸업 로드맵 | UNKNOWN | 0 | 보호 자료 1표본의 3대안은 부분 충족 |
| 조건부 요건 전체 충족 | UNKNOWN | 보호 학생 사례 0/3 | 합성 최적화 목표와 별도 |
| 잘못된 확정·수강 조건·인정 위반 | UNKNOWN | 전수 평가의 하드조건 위반 0 | 실제 데이터 전체에 대한 보증은 미확인 |
| 공식 RAG 신규 질문 | UNKNOWN | 98/100 hybrid 상위 10·음성 | 긍정 78/80, 음성 20/20 |
| BASIC 신규 상담 | UNKNOWN | 100/100 | 전용 개발 DB의 합성 학생 |
| Python·Edge | 768/768 | 785/785 | 통합 회귀 |
| 격리 pgTAP | 209/209 | 209/209 | DB 검증 |
| 누적 API 비용 | $0.03088475 | $0.03088475 | 신규 0, 미정산 0 |
| 학교 관계자 연락 | 0 | 0 | 외부 제출·원격 변경 0 |

## 로드맵 전략

세 구현 경로의 200문제 비교다. 조건부 졸업 상태는 전체 A13 판단과 자격·미래 개설까지 필요하므로 이 소규모 최적성 표본으로 집계하지 않았다.

| 전략 | 합성 요건 충족 | 조건부 충족 | 목표 학기 내 가능 | 학기별 부담 비교 | 독립 검산 | p95 |
|---|---:|---|---:|---|---:|---:|
| R0 기존 기준 | 별도 동결 비교 미실행 | — | — | — | — | — |
| R1 완전 충족 우선 별도 전략 | 미실행 | — | — | — | — | — |
| R2 최단 | 164/200 | 미측정 | 164/200 | 목적값 일치 | 164/164 | 7.14 ms |
| R3 균형 | 164/200 | 미측정 | 164/200 | 최고 학기학점 목적값 일치 | 164/164 | 10.02 ms |
| R4 선수 위험 완화 별도 전략 | 미실행 | — | — | — | — | — |
| R5 개설 근거 우선 | 164/200 | 미측정 | 164/200 | 목적값 일치 | 164/164 | 9.26 ms |

보호 자료의 244후보 반복 계산은 p50 1910 ms, p95 3349 ms다. 현재 공식 자격 근거에서 ELIGIBLE 실증 분모 0을 유지했다. 신입생 F0와 마일리지 balanced가 기본이며 이전 20/36, 48/60, 확정 자격 0/60의 이전 공식 평가를 이번 합성 결과로 바꾸지 않았다.

## 구현 및 검증 자료

- 학점·재수강 [credit_engine.py](../apps/api/credit_engine.py), [academic_routes.py](../apps/api/academic_routes.py), [graduation_engine.py](../apps/api/graduation_engine.py)
- 공식 학사 규칙 [a13_adopted.py](../apps/api/a13_adopted.py), [audit_final04b_sources.py](../scripts/audit_final04b_sources.py)
- 학기별 계획 [personal_roadmap.py](../apps/api/personal_roadmap.py), [roadmap_solver.py](../apps/api/roadmap_solver.py), [roadmap_prerequisites.py](../apps/api/roadmap_prerequisites.py), [personal_timetable_routes.py](../apps/api/personal_timetable_routes.py)
- 상담과 독립 평가 [agent_tools.py](../apps/api/agent_tools.py), [evaluate_final04b.py](../scripts/evaluate_final04b.py), [evaluate_final04b_counseling.py](../scripts/evaluate_final04b_counseling.py), [test_final04b_edge.py](../tests/test_final04b_edge.py)

학사 [A13](FINAL_04_B_A13_AUDIT.md) · [B01/B02](FINAL_04_B_B01_B02_VERIFICATION.md) · [GPA](FINAL_04_B_GPA_REPORT.md) · [재수강](FINAL_04_B_RETAKE_EQUIVALENCE_REPORT.md) · [인정](FINAL_04_B_CREDIT_RECOGNITION_REPORT.md) · [졸업 규칙](FINAL_04_B_GRADUATION_RULES_REPORT.md)

로드맵 [학생 학적](FINAL_04_B_STUDENT_CONTEXT_REPORT.md) · [선수조건](FINAL_04_B_PREREQUISITE_OPTIMIZATION.md) · [최적화](FINAL_04_B_ROADMAP_ALGORITHM_DESIGN.md) · [독립 검산](FINAL_04_B_ROADMAP_INDEPENDENT_VALIDATION.md) · [목표 학기](FINAL_04_B_GRADUATION_FEASIBILITY_REPORT.md) · [개설 근거](FINAL_04_B_FUTURE_OFFERING_REPORT.md)

검증 [신규 평가](FINAL_04_B_ACADEMIC_EVALUATION.md) · [RAG](FINAL_04_B_RAG_REPORT.md) · [상담](FINAL_04_B_COUNSELING_REPORT.md) · [성능](FINAL_04_B_PERFORMANCE_REPORT.md) · [회귀](FINAL_04_B_REGRESSION_REPORT.md) · [자료 한계](FINAL_04_B_DATA_LIMITATIONS.md) · [외부 행동](FINAL_04_B_EXTERNAL_ACTION_AUDIT.md)

## 재현

~~~powershell
$env:UV_PROJECT_ENVIRONMENT = ".venv\dev"
uv run --locked python -m scripts.audit_final04b_sources artifacts/private/final04b/protected-verification.json
uv run --locked python -m scripts.evaluate_final04b artifacts/private/final04b
uv run --locked python -m scripts.evaluate_final04b_counseling artifacts/private/final04b
uv run --locked python -m pytest -q tests/test_final04b_academics.py tests/test_final04b_prerequisites.py
uv run --locked python -m scripts.local_supabase test-db
~~~

기준 63dd9b84f99dd6b57c2b02948688ae88f66ab964. 종료 커밋은 final-04-b 태그와 ZIP MANIFEST에서 확인할 수 있다. D54 작업 트리와 D73을 보존했다.

검토 ZIP 다섯 개는 artifacts/private/final04b에 있다. EVALUATION, SOURCE, DOCUMENTATION과 함께 보고서의 Python 복사본 ZIP과 Markdown ZIP을 제공한다. 보호 학생 자료는 비교 상태와 집계로 공유한다.
