# FINAL-04-A-FIX · 공식 자료 확보와 수강 자격 보완

**PARTIAL · 2026-12-05 KST**

공식 590분반과 기존 보관 키를 대조했다. C01의 공식 2026-2 관측을 실제 개발 DB에서 69분반에 연결했다. 유의사항 30건과 UIC First 25분반이 포함된다. 공개 학부대학 2027-1 전공 진입 PDF를 확보해 출처와 학기를 구분하고 로컬 RAG에 한 건을 추가했다. 이 PDF는 분반별 개설이나 수강 자격 판단 자료와 구분한다. [공식 PDF](https://uc.yonsei.ac.kr/uc/notice/student-notice.do?articleNo=15644&attachNo=15307&mode=download)

과목과 신청 유형의 자격을 분리했다. 학기별 학적 확인, 복학신청과 승인 일정, 재수강의 세 가지 상태를 공통 엔진에 연결했다. 경제학부 우선수강 선택과 사용자 확인 배정의 마일리지 차감을 별도로 계산한다. 일반 마일리지에서 확정 후보의 전역 최대값을 계산하며 실제 확보 과목만으로 가능할 때의 최대 0과 불가능을 구별한다.

## 실제 비교

| 항목 | FINAL-04-A | FIX 이후 |
|---|---:|---:|
| 공식 개설 분반 | 590 | 590 |
| 신규 개별 분반 상세 | 0 | 0 |
| C01 유의사항의 공식 활성 분반 연결 | 0 | 30 |
| 공식 강의계획서·필수 선수 규칙 | 10·3 | 10·3 |
| 공식 마일리지 관측·공개 억제 | 424·16 | 424·16 |
| 특정 신청 유형 근거 | 63분반 | 63분반 및 C01 UIC First 근거 25분반 |
| 공식 정원/잔여석 표 관측 | 25 | 25 |
| 실제 선발 집계 | 0 | 0 |
| 기존 자료 기준 810건 | 810/810 | 810/810 |
| 신규 근거 포함 불가·확인 필요·공식 ELIGIBLE | 678·132·0 | 690·120·0 |
| 신입생 목표 학점 가능 | 20/36 | 20/36 |
| 마일리지 조건부 가능 | 48/60 | 48/60 |
| 마일리지 확정 자격 시간표 | 0/60 | 0/60 |
| Python·Edge·pgTAP | 325/325·209/209 | 768/768 (237.39초) · 209/209 |
| 학교 연락·이메일·문의·실제 포털 변경 | 각각 0 | 각각 0 |

C01 적용으로 12건의 기존 미확인 조건을 경제학부 우선수강 불가로 재판정했다. 기존 평가 키는 보존했다. 신규 합성 432건의 자격 구분과 확정·조건부 스케줄을 별도로 테스트했다. 실제 공식 수강 가능 판정 분모는 0이다. 합성 결과는 공식 데이터가 충분한 시점의 엔진 연동 검증이다.

직접 계측한 학교 자료 GET은 2건, 시작 간격은 10.078초다. 신규 유료 API 비용 편차는 $0이고 누적 원장은 $0.03088475, 미정산 $0이다. Codex 사용량은 UNKNOWN이다.

## 남은 검증

신규 분반 상세 5~10개와 신규 공식 계획서 실수집, 복수 공식 문서 독립 추출 200문장, 실제 공개 선발 집계는 미충족이다. C06의 필수 선수 문구에서 학교가 인정하는 정확한 학정번호와 대체·면제 범위를 확인하지 못했다. 복합 선수 조건의 내역 판정은 지원하지만 졸업 로드맵의 자동 순서 최적화는 단일 공식 필수 코드 범위에 머문다. 실사용자 학적은 조회하지 않았고 새 학적 연동은 합성 계정으로 검증했다.

## 구현 파일

| 기능 | 프로젝트 파일 |
|---|---|
| 자격·신청 기간 및 저장 | [section_eligibility.py](../apps/api/section_eligibility.py), [registration_policy.py](../apps/api/registration_policy.py), [student_routes.py](../apps/api/student_routes.py) |
| 시간표·로드맵 | [personal_timetable.py](../apps/api/personal_timetable.py), [personal_timetable_routes.py](../apps/api/personal_timetable_routes.py), [timetable_inputs.py](../apps/api/timetable_inputs.py), [roadmap_inputs.py](../apps/api/roadmap_inputs.py) |
| 신입생 전략 | [freshman_evaluation.py](../apps/api/freshman_evaluation.py), [freshman_dynamic.py](../apps/api/freshman_dynamic.py), [freshman_strategy.py](../apps/api/freshman_strategy.py) |
| 마일리지 전략 | [verify_joint_mileage.py](../scripts/verify_joint_mileage.py), [mileage_joint.py](../apps/api/mileage_joint.py), [mileage_robust.py](../apps/api/mileage_robust.py), [mileage_strategy.py](../apps/api/mileage_strategy.py), [mileage_strategy_routes.py](../apps/api/mileage_strategy_routes.py) |
| 자료 및 독립 검증 | [catalogue_capture.py](../collectors/yonsei/catalogue_capture.py), [index_official_knowledge.py](../scripts/index_official_knowledge.py), [audit_final04a_fix.py](../scripts/audit_final04a_fix.py), [test_final04a_fix.py](../tests/test_final04a_fix.py), [test_final04a_edge.py](../tests/test_final04a_edge.py) |

## 재현 및 검토 자료

```powershell
$env:UV_PROJECT_ENVIRONMENT = ".venv\dev"
uv run --locked python -m scripts.local_supabase migrate-dev
uv run --locked python -m scripts.audit_final04a_fix artifacts/private/final04a/eligibility-contract.json artifacts/private/final04a-fix
uv run --locked python -m pytest -q tests/test_final04a_fix.py tests/test_mileage_robust.py
uv run --locked python -m scripts.local_supabase test-db
```

기준 커밋 `8fb25415d1b7f6891ca2ae5506cf6ffcd5076a44`. 종료 커밋은 `final-04-a-fix` 태그와 ZIP MANIFEST에 기록한다. D54 작업 트리 변경, D73 및 기존 전략 기본을 보존했다.

`artifacts/private/final04a-fix`에 EVALUATION·SOURCE·DOCUMENTATION 검토 ZIP 세 개, `REVIEW_FINAL_04_A_FIX_PYTHON.zip`과 `REVIEW_FINAL_04_A_FIX_MARKDOWN.zip`을 저장한다. Python 복사본은 저장소 상대 경로를 유지한다.

[공식 획득 결과](FINAL_04_A_FIX_ACQUISITION_REPORT.md) · [근거 확보율](FINAL_04_A_FIX_DATA_COVERAGE.md) · [학생 학적](FINAL_04_A_FIX_STUDENT_FACTS.md) · [확정 마일리지](FINAL_04_A_FIX_CONFIRMED_MILEAGE.md) · [독립 검증](FINAL_04_A_FIX_INDEPENDENT_EVALUATION.md) · [전략 비교](FINAL_04_A_FIX_STRATEGY_REEVALUATION.md) · [회귀](FINAL_04_A_FIX_REGRESSION.md) · [미확보](FINAL_04_A_FIX_MISSING_DATA_REGISTER.md) · [외부 행동](FINAL_04_A_FIX_EXTERNAL_ACTION_AUDIT.md)
