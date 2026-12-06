# FINAL-04-A · 공식 수강 자격과 자료 확보

**PARTIAL · 2026-12-05 KST**

공식 분반 590개와 보관 자료를 모두 연결했다. 경제학부 공식 정원 표 25건을 전용 개발 DB에 적재했고, 분반별 필수 선수 조건을 2개에서 3개로 늘렸다. 일반 마일리지, 1학년 별도 신청, 경제학부 우선수강의 확인된 조건을 구분해 결정론 엔진에 적용했다. 일반 편람의 전체 분반별 제한은 부족해 확정 자격 시간표는 0/60이다.

## 검증 결과

| 항목 | 기존 | 개선 후 | 판정 |
|---|---:|---:|---|
| 공식 분반 | 590 | 590 | 정상 575·폐강 15 |
| 강의계획서 | 10 | 10 | 원본 해시 10건 일치 |
| 필수 선수과목 | 2 | 3 | 분반별 검증 |
| 학년 자격 근거 | 명시 분반 제한 0/590 | 신청 유형 근거 63/590 | 2026-2 경제학부 신촌 범위 |
| 전공 자격 근거 | 명시 제한 0/590 | 우선수강 근거 63/590 | 일반 신청에 확대하지 않음 |
| 공식 규칙 추출 정확도 | 미확인 | 미확인 | 독립 공식 문장 200개 미충족 |
| 자격 독립 평가 | 별도 기준 | 810/810 | 공식 분반 3개·합성 학생 |
| 잘못된 ELIGIBLE | 과거 근거 별도 | 0건 | 실제 ELIGIBLE 평가 분모 0 |
| 신입생 목표 학점 조건 | 20/36 | 20/36 | 기준 F0 유지 |
| 마일리지 조건부 시간표 | 48/60 | 48/60 | 균형형·D73 유지 |
| 확정 자격 시간표 | 0/60 | 0/60 | 전체 자료 부족 |
| 외부 학교 연락·이메일·문의 | 0 | 각각 0건 | 도구 실행 범위 |
| 승인 범위 위반·포털 신청 | 0 | 각각 0건 | 도구 실행 범위 |
| Python·Edge | 320/320 | 325/325 (224.49초) | 최종 로그 |
| pgTAP | 201/201 | 209/209 | PASS |

## 자료와 연동

- D26 공개 편람 진입 GET 한 건과 공개 엑셀 GET 한 건이 HTTP 200이었다. 순차 시작 간격은 9분 13초였다. 편람 상세 및 신규 계획서의 실사이트 자료는 미확보 상태다. 공식 게시문 읽기 도구의 서버 전송은 캐시를 포함해 계측하지 못했다.
- 2026-2 UIC First 이후 공식 잔여석 표는 2026-08-06 게시 시점의 기본정원·현인원·표시 상한을 보존한다. 기존 마일리지 통계 424분반과 억제 16건을 보존했다. 실제 배정 하한과 학생별 배정 자료는 미확보다. [공식 잔여석 공지](https://economics.yonsei.ac.kr/economics/community/under_notice.do?articleNo=476149&mode=view)
- 590와 588의 차이는 2023-1 ECO4862-01-00과 2023-2 ECO4121-01-00이다. 전공·학년 마일리지 필드는 신청자 신분이 아닌 정원 표시라는 공식 표 근거를 기록했다. `hy`의 의미는 학년 표시까지 확인했다.
- 2026-2 교무처와 경제학부 공지에서 신청 유형을 확인했다. 2027-1 UIC First 70/30 변경은 별도 참조로 기록했다. 해당 최신 분반 및 기간 자료는 미확인이다. [교무처 안내](https://yonsei.ac.kr/bbs/sc/58/943624/artclView.do) · [경제학부 우선수강](https://economics.yonsei.ac.kr/economics/community/under_notice.do?articleNo=474879&mode=view) · [2027-1 UIC 변경](https://economics.yonsei.ac.kr/economics/community/under_notice.do?articleNo=485431&mode=view)
- 기존 `student_majors`의 확정 소유자 학적을 사용한다. 공식 PDF 해시와 분반 개정을 일치시켜야 선수 규칙이 투영된다. 권장, 충돌, 확인 필요 상태를 유지했다. 로드맵·시간표·신입생·마일리지·계획 재검증과 연결했다. RAG의 해당 선수 근거 1행을 새로 색인했다.
- 로컬 BASIC 재평가에서 상담 25/100, 신규 99/100, 정보 부족 50/50을 확인했다. 과거 Luna 응답 재생은 500/500 및 다중 턴 150/150이다. 누적 원장 $0.03088475, 미정산 $0, 이번 단계 비용 $0. Codex 잔여량은 UNKNOWN이다.

## 남은 검증

포털 분반 상세 5~10개와 신규 PDF의 실수집, 공식 문장 200개 독립 추출, 실제 선발 자료를 확보하지 못했다. 신청 유형과 학기별 범위를 적용하며 개인별 승인, 상세 날짜·시각, 대체 및 면제 규칙은 자료가 확인된 범위까지만 적용한다. 소유자 전공 데이터가 없거나 충돌하면 추가 확인을 표시한다. 전체 확정 자격의 실증 검증은 그 근거가 확보돼야 가능하다.

## 재현

전용 개발 DB와 격리 테스트 DB를 사용한다. 상세 실행 로그와 평가 입력·결과는 `artifacts/private/final04a`에 저장했다.

```powershell
$env:UV_PROJECT_ENVIRONMENT = ".venv\dev"
uv run --locked python -m scripts.local_supabase migrate-dev
uv run --locked python -m scripts.audit_final04a artifacts/private/final04a/replay
uv run --locked python -m scripts.simulate_final03 artifacts/private/final04a/mileage-final/cases.json artifacts/private/final04a/mileage-sim-replay.json --repetitions 5000 --seed 826179
uv run --locked python -m scripts.evaluate_final02 artifacts/private/final04a/freshman-final.json artifacts/private/final04a/freshman-sim-replay.json --repetitions 5000
uv run --locked python -m scripts.local_supabase test-db
```

F0~F11은 `freshman_evaluation.py`, `freshman_dynamic.py`, `freshman_strategy.py`에서 확인한다. M0~M12는 `verify_joint_mileage.py`, `mileage_joint.py`, `mileage_robust.py` 및 관련 평가 스크립트에서 확인한다.

기준 커밋 `e5d90c70ee2045cacf54c430acb17e11024b80f0`. 종료 커밋은 로컬 태그 `final-04-a`와 각 ZIP의 MANIFEST에 기록한다. D54 사용자 변경과 D73을 보존했다.

`artifacts/private/final04a`의 검토 ZIP은 `REVIEW_FINAL_04_A_EVALUATION.zip`, `REVIEW_FINAL_04_A_SOURCE.zip`, `REVIEW_FINAL_04_A_DOCUMENTATION.zip`이다.

[공식 인벤토리](FINAL_04_A_SOURCE_INVENTORY.md) · [필드 의미](FINAL_04_A_FIELD_SEMANTICS_REPORT.md) · [독립 평가](FINAL_04_A_INDEPENDENT_EVALUATION.md) · [전략 비교](FINAL_04_A_STRATEGY_REEVALUATION.md) · [통합 회귀](FINAL_04_A_REGRESSION_REPORT.md) · [미확보 자료](FINAL_04_A_MISSING_DATA_REGISTER.md) · [외부 행동 감사](FINAL_04_A_EXTERNAL_ACTION_AUDIT.md)
