# FINAL 07 최종 검증 보고서

전체 P0는 **PARTIAL**, RELEASE PREP는 **NOT_READY**, 공개 배포는 **NOT_RUN**이다.
지속 부하를 사용자 지시에 따라 연기해 조건부 종료한다.

## 검증 기준

- 시작 제품 `609ef78e75fbaa44cd79d33211f3a63a66e1b33f`, 시작 보고서 `48793145e77a6458389c295a4bd0b2cf7d065a64`
- 검증 제품 `f0d0f3892fe02c66b80f9e20b3af74247a82960d`, 패키지 기준 체크포인트 `48ee65053438797d70e39a403631c3550ab24227` (태그 `final-07-review-product`)
- 앱 트리 `fba3082506f711937ca02752522ef965b591fe3e`. 이번 재개 작업은 검증과 문서 변경만 포함한다.
- `uv.lock` SHA-256 `5c230bcd7e58bc02044fc9fc5233c9d716937b01fa48a68f400146e6fc0945c3`
- `apps/web/package-lock.json` SHA-256 `1b34b18db08d718657e619017f0af2cbd80aa08e253d12fcccd1f0b2d976429a`
- 평가 계약, 입력 데이터 해시, 원본 증거 경로와 종료 코드는 외부 sidecar에 기록했다.

## ROUND와 단계별 경과

- [ROUND 001](FINAL_07_ROUND_001_REPORT.md)
- [ROUND 002](FINAL_07_ROUND_002_REPORT.md)
- [ROUND 003](FINAL_07_ROUND_003_REPORT.md)
- [ROUND 004](FINAL_07_ROUND_004_REPORT.md)
- [ROUND 005](FINAL_07_ROUND_005_REPORT.md)
- [ROUND 006](FINAL_07_ROUND_006_REPORT.md)
- [ROUND 007](FINAL_07_ROUND_007_REPORT.md)
- [ROUND 008](FINAL_07_ROUND_008_REPORT.md)
- [ROUND 009](FINAL_07_ROUND_009_REPORT.md)
- [ROUND 010](FINAL_07_ROUND_010_REPORT.md)
- ROUND 001~005에서 솔버 대기열, 자연어 해석, 실제 서비스 검증, 임베딩 로딩의 경합과 불필요한 모델 파일 접근을 개선했다.
- ROUND 006~010에서 신규 Edge 여정, 단기 부하, 지속 부하 중단, 권한 및 합성 복원, 동일 앱 트리의 통합 검증을 기록했다.
- 이전 Agent 잔여 사례의 해결과 브라우저 초기 실패는 [시작 기준선](FINAL_07_00_BASELINE_AND_REMAINING_ISSUES.md)과 ROUND별 보고서에서 확인할 수 있다.

| 단계 | 결과 및 근거 |
| --- | --- |
| 00 | DONE · [FINAL 07-00 · 기준선과 잔여 오류](FINAL_07_00_BASELINE_AND_REMAINING_ISSUES.md) |
| 01 | DONE · [FINAL 07-01 · 사용자 여정과 화면 구조](FINAL_07_01_USER_JOURNEY_ARCHITECTURE.md) |
| 02 | PARTIAL · [FINAL 07-02 · 사용자 기능과 실제 호출 경로](FINAL_07_02_PRODUCTION_PATH_INTEGRATION.md) |
| 03 | PARTIAL · [FINAL 07-03 · 학사관리 디자인 시스템](FINAL_07_03_DESIGN_SYSTEM.md) |
| 04 | DONE · [FINAL 07-04 · 프로젝트 인증과 온보딩](FINAL_07_04_AUTH_ONBOARDING.md) |
| 05 | DONE · [FINAL 07-05 · 학적 등록 이력과 계산 갱신](FINAL_07_05_ACADEMIC_PROFILE.md) |
| 06 | DONE · [FINAL 07-06 · 개인 학사 대시보드](FINAL_07_06_DASHBOARD.md) |
| 07 | DONE · [FINAL 07-07 · 실제 학기별 GPA 및 취득학점](FINAL_07_07_GPA_INTERFACE.md) |
| 08 | DONE · [FINAL 07-08 · 졸업요건 진단과 공식 근거](FINAL_07_08_GRADUATION_AUDIT.md) |
| 09 | DONE · [FINAL 07-09 · 학기별 로드맵과 실제 시간표 연결](FINAL_07_09_ROADMAP_VISUALIZATION.md) |
| 10 | DONE · [FINAL 07-10 · 실제 AI 학사 상담](FINAL_07_10_AGENT_INTERFACE.md) |
| 11 | PARTIAL · [FINAL 07-11 · 개인화 편집과 검산 비교](FINAL_07_11_PERSONALIZATION_COMPARISON.md) |
| 12 | DONE · [FINAL 07-12 · 공식 개설과목 검색과 추천](FINAL_07_12_COURSE_RECOMMENDATION.md) |
| 13 | PARTIAL · [FINAL 07-13 · 공식 분반 시간표와 수강신청 전략](FINAL_07_13_TIMETABLE_ENROLLMENT.md) |
| 14 | PARTIAL · [FINAL 07-14 · 계획 저장·채택·복원](FINAL_07_14_PLAN_PERSISTENCE.md) |
| 15 | PARTIAL · [FINAL 07-15 · 반응형 화면과 접근성](FINAL_07_15_MOBILE_ACCESSIBILITY_RECOVERY.md) |
| 16 | PARTIAL · [FINAL 07-16 · 동시 사용자 부하 검증 계약](FINAL_07_16_CONCURRENT_LOAD.md) |
| 17 | PARTIAL · [FINAL 07-17 · 권한·비용·합성 백업 복구](FINAL_07_17_SECURITY_COST_BACKUP.md) |
| 18 | DONE · [FINAL 07-18 · 통합 검증 및 반복 개발](FINAL_07_18_E2E_AUTONOMOUS_ITERATION.md) |
| 19 | DONE · [FINAL 07-19 · 독립 재현과 RELEASE PREP 판정](FINAL_07_19_REPRODUCTION_RELEASE_READINESS.md) |

## 재사용한 제품 검증

| 항목 | 결과 |
| --- | --- |
| 기존 Agent · 복합 대화 · 5턴 이상 장기 대화 | 1,000/1,000 · 100/100 · 60/60 |
| H3 신규 합성 Agent · 자연어 · 지원 범위 | 200/200 · 100/100 · 85/85 |
| 기존 자연어 | 회귀 300/300 · 개발 원본 174/200 · 개발 의미 정규화 187/200 · 이전 독립군 회귀 100/100 |
| 실제 API·격리 DB 및 기존 Edge | 200/200 · 40/40 |
| 신규 사용자 여정 및 모바일·키보드 조합 | 60/60 · 24/24 |
| 보안·권한 및 장애 복구 | 권한 30/30 · HTTP 15/15 · Edge 4/4 · 합성 백업 복원 1/1 |
| 합성 DB·Storage 복원 | 16.80초. 복원 전후 파일 해시 및 소유자 접근 검증 |
| 합성 로드맵 | 기존 계약 66건 실행 · 신규 계약 66/66 |
| 보호 학적 로드맵 | 기존 카탈로그 20/20 · 최신 카탈로그 회차별 18/20 → 13/20 → 19/20 → 20/20 |
| 단기 부하 | 1·5·20·50인 검증 완료. 50인 1,000/1,000 |

## 이번 실행의 검증

- Python·Edge 회귀 총 951개 ID를 대조했다. 필수 통과 945, 필수 실패 0, 필수 미실행 0, 선택 모델 학습 기능 건너뜀 6이다.
- 기본 회귀 925건에서 별도 실행된 20건을 합쳤다. 첫 실행의 공식 RAG Edge 테스트는 Windows 임시 폴더 오류로 실패했다. 새 전용 임시 폴더에서 같은 테스트를 재실행했고 최초 결과도 보존했다.
- Ruff PASS, TypeScript PASS, ESLint PASS, 프로덕션 빌드 PASS.
- 최종 ZIP을 압축 해제한 Windows 작업 폴더에 Python 3.12.4 잠금 환경을 설치했다. CP-SAT 최대화 해 10, 실제 H3 Agent 200/200과 자연어 100/100을 독립 검산기로 확인했다.
- 별도 합성 Supabase 마이그레이션 PASS, pgTAP 252/252 PASS. 실제 API 및 브라우저 재현 판정은 아래 수준별 결과를 따른다.
- 합성 테스트 DB에는 ZIP에 포함된 개발 기준 seed를 먼저 적용했다. 복구 메일은 ZIP 전용 합성 스택에서만 활성화하고 Supabase 예약 범위 밖의 루프백 포트를 사용했다.
- ZIP 단기 동시 요청은 5인 100/100, 사용자 격리 오류 0건이었다.
- 외부 유료 API 호출 0건. 운영 DB, 보호 학적 원본, Git 원격 및 공개 배포 작업은 수행하지 않았다.

## 검토 ZIP과 압축 해제본 재현

| ZIP | 파일 수 | 바이트 | SHA-256 |
| --- | ---: | ---: | --- |
| `REVIEW_FINAL_07_DOCUMENTATION.zip` | 410 | 1214537 | `afba39e770a99a60fa1b36e56eeb431550478335e2926ee47da7940af077f1ba` |
| `REVIEW_FINAL_07_EVALUATION.zip` | 53 | 535867 | `754666739db64887b21bbe4166c18a20a2fec53001b3bb89bfdd9da1777b4b15` |
| `REVIEW_FINAL_07_MARKDOWN.zip` | 380 | 762563 | `5230a2df7b400ee63750d7abc900d621ba22ac0dbd5b2fe02b19d1b1d444a75c` |
| `REVIEW_FINAL_07_PORTABLE.zip` | 819 | 2387562 | `1190ec5f51497b4b70d13eb5f4cb27a8044160619abce6d866faf4bcfb799e2f` |
| `REVIEW_FINAL_07_PYTHON.zip` | 304 | 899033 | `65f5dbb85c50a95e8fcc5c5578387fd1877c7fc3dac10321f7f0d22e49d755d6` |
| `REVIEW_FINAL_07_SOURCE.zip` | 414 | 1190034 | `190f829b22b7216d490f7967b69d682438a937ab19b288440201d73770d2f965` |
| `REVIEW_FINAL_07_REPRODUCIBLE.zip` | 839 | 2468415 | `158663a0967c083f442a137a47b0a3c3462bce0046b89de971e3adcfafb2e629` |
| `REVIEW_FINAL_07_UI_UX.zip` | 7 | 99117 | `57eb7dc5180d7f9f2a65258b3c656c0a12ffdc92c13611a24f5f877eefa3ff0d` |

| 계층 | 판정 |
| --- | --- |
| LEVEL 1 | PASS |
| LEVEL 2 | PASS |
| LEVEL 3 | PASS |
| LEVEL 4 | PASS |
| LEVEL 5 | PASS |

Linux와 독립 호스트는 NOT_RUN이다. 동일 Windows 호스트에서 새로 압축 해제한 폴더와 별도 합성 DB를 사용했다. 원래 ZIP을 수정하지 않았으며 재현 결과는 외부 sidecar에 기록했다.

## 지속 부하와 공개 운영

- 완료 10회, 중단 1회, 보류 4회다. 1·5·10인은 각각 세 회차를 완료했다. 20인 첫 회차는 7,897/7,897, DB 오류 0건, 격리 오류 0건, 조회 p95 2.118초, 로드맵 p95 3.807초다.
- 20인 2회차 INTERRUPTED. 20인 3회차와 50인 세 회차 DEFERRED. 이번 실행에서 지속 부하 시험을 실행하지 않았다.
- 지속 부하 원본 SHA-256 `03fc9ad0d2f6f3b4db6ef24bc54e26afe69fdf9b558e066be93f45ba9f37a44d`. 재개 명령과 환경 기준은 상태 파일의 `sustained_load`에 있다.
- CPU, 메모리, DB 연결 및 솔버 자원 측정은 [부하 검증](FINAL_07_16_CONCURRENT_LOAD.md)에 있다. 솔버 동시 실행은 2개로 제한했다.
- BASIC의 생성형 모델 호출 비용은 0이다. 운영 인프라 실측 단가는 미확정이며 월간 활성 사용자당 제품 20회·솔버 2회 가정으로 산정한다. [비용 계약](FINAL_07_17_SECURITY_COST_BACKUP.md)
- 공식 미래 분반·시간표, 일부 학적 및 이수구분, 수강 정원·마일리지의 미확인 범위는 기존 단계 보고서의 한계를 유지한다.
- 합성 계정 삭제 절차는 먼저 대상 계정 소유 Storage 객체를 지우고 Auth 계정을 삭제한 뒤, 이전 계정의 학적 접근 차단과 다른 계정의 접근 유지를 확인했다. 실제 운영에서 적용할 신원 확인과 백업 보존 기간은 공개 전 운영 정책으로 확정해야 한다.
- 독립 호스트와 실제 운영 인프라 점검, 원래 계약의 잔여 지속 부하 및 미충족 검증은 공개 운영 전에 필요하다. 현재 즉시 필요한 사용자 직접 조치는 확인되지 않았다.

### 남은 비연기 항목

- 없음

재개 시 상태 파일의 `resume_010`과 `sustained_load`를 확인한다. 압축 해제 폴더 및 잠금 환경 경로와 개별 명령의 종료 코드는 상태 파일에 연결돼 있다. [재현 실행 절차](FINAL_07_19_REPRODUCTION_RELEASE_READINESS.md)

이번 Windows 실행에서 별도 `f07zip010` 합성 DB를 사용했다. 테스트 DB에는 `supabase/development_seed.sql`을 적용한 다음 `python -m scripts.seed_final065_catalogue --kind test`를 실행했다. Edge 사용자 여정과 모바일은 `f07zipauth` 테스트 스택에서 실행했다. 이 스택의 로컬 메일함은 예약 범위 밖의 포트를 사용하고, 비밀번호 복구 템플릿에 `Recovery code: {{ .Token }}`을 포함했다. 실제 SMTP나 운영 인증 설정은 사용하지 않았다.

결합 브라우저 실행에서 여정 60건 뒤 모바일 탭 이동 검증이 실패했다. 원래 실행 기록을 보존하고 동일한 제품 소스와 검증 조건으로 여정과 모바일을 분리해 실행했다.

외부 증거는 `artifacts/private/final07/`의 `review-packages.json`, `repro-evidence.json`, `final-verification.json`, `release-readiness.json`, `FINAL_07_AUTORUN_STATE.json`에 있다.
