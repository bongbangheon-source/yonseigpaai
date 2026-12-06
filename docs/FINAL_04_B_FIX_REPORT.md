# FINAL-04-B-FIX · 학사 서비스 운영 연결

**PARTIAL · READY_FOR_UI_WITH_DATA_LIMITATIONS · 2026-12-05 KST**

공식 근거로 학점 계산, 졸업 진단, 로드맵을 연결했다. 공식 분반 590건을 유지하고 공지·교류 첨부·기존 채플 안내의 추가 관측 2,565건을 전용 로컬 Supabase에 적재했다. 운영 로드맵의 후보 근거는 3,155분반·고유 1,295과목이다. 60개 합성 학생 조건 중 34개에서 전체 졸업요건의 조건부 충족안을 생성했다. 현재 학기 수강 자격 또는 미래 개설이 미확인인 경우 조건을 따로 표시한다.

| 검증 항목 | 기존 | FIX |
|---|---:|---:|
| 기존 공식 분반 | 590 | 590 |
| 전체 로드맵 개설 관측 | 590 | 3,155 |
| 로드맵 고유 과목 | 75 | 1,295 |
| 추가 대학교양 분반 관측 | 0 | 1,076 |
| 추가 교양 영역 매핑 | 0 | 972개 학년도·과목 조합 |
| 공식 동일과목 재수강 관계 | 운영 미연결 | 1쌍·2방향 |
| 별도 채플·RC101 관측 | 공식 후보 미연결 | 20·75분반 |
| B01 일치·불일치·미검증 | 18·0·31 | 18·0·31 |
| 보호 학생 전체요건 충족 | 0/3 | 0/3 |
| 대규모 A13 합성 평가 | 미실행 | 60건 |
| 조건부 전체 충족·부분·불가능·자료 부족 | 미실행 | 34·18·4·4 |
| 대안별 독립 제약 검산 | 미실행 | 167개 |
| 검증된 범위에서 잘못된 확정 | 미실행 | 0건 |
| 추가 유료 API 비용·학교 연락 | 0 | $0·0건 |

A13의 남은 편입·이중전공 근거, 개인 교양 배정, 미래의 공식 분반과 선수조건은 확인을 더 해야 한다. 보호 학생 사례에는 신규 자료로 채플과 두 교양 영역 문제가 해소된 대안이 나왔다. 나머지 요건과 후보 확대 이후 솔버 품질 한계는 비교 보고서에 남겼다. 확대된 전체요건 60건의 p95는 19.66초였다. 기존 약 3.35초와 입력 규모가 다르며 UI에서 응답 시간이 길어질 수 있다.

기준 커밋 d9f810b9e6494db6348a4da0c1b28353f0386805. 종료 커밋은 final-04-b-fix 태그와 각 ZIP MANIFEST에 기록한다. FINAL-05 진입은 UI 개선 범위에서 가능하다. FINAL-05는 착수하지 않았다.

## 검토 자료

- [운영 연결](FINAL_04_B_FIX_OPERATIONAL_WIRING.md) · [공통 학사 컨텍스트](FINAL_04_B_FIX_ACADEMIC_CONTEXT.md) · [교양 영역](FINAL_04_B_FIX_LIBERAL_AREA_OPTIMIZATION.md) · [채플·RC·인증](FINAL_04_B_FIX_NONCREDIT_REQUIREMENTS.md)
- [동일교과목](FINAL_04_B_FIX_EQUIVALENCE_REPORT.md) · [기존 자료 재추출](FINAL_04_B_FIX_LEGACY_DATA_RECOVERY.md) · [공식 자료 확보](FINAL_04_B_FIX_OFFICIAL_DATA_ACQUISITION.md) · [확보율](FINAL_04_B_FIX_DATA_COVERAGE.md)
- [로드맵 검증](FINAL_04_B_FIX_ROADMAP_VALIDATION.md) · [보호 학생 비교](FINAL_04_B_FIX_PROTECTED_STUDENT_COMPARISON.md) · [복합 상담](FINAL_04_B_FIX_COUNSELING_REPORT.md) · [실제 API·Edge](FINAL_04_B_FIX_RUNTIME_INTEGRATION.md)
- [독립 검산](FINAL_04_B_FIX_PORTABLE_VALIDATION.md) · [회귀](FINAL_04_B_FIX_REGRESSION.md) · [미확보 근거](FINAL_04_B_FIX_MISSING_DATA_REGISTER.md) · [외부 행동 감사](FINAL_04_B_FIX_EXTERNAL_ACTION_AUDIT.md)

검토 ZIP 여섯 개를 artifacts/private/final04b-fix에 둔다. PYTHON과 MARKDOWN ZIP은 보고서가 참조하는 파일의 사본이며 저장소 상대 경로를 유지한다.
