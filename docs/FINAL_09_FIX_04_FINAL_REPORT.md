# FINAL 09 FIX 04 결과

**핵심 경로 검증 완료 · FINAL 10 배포 준비 검토 가능.**

## 자료와 엔진 연결

| 범위 | 분류 | 근거 및 적용 |
| --- | --- | --- |
| A13·목표 학기·학점 한도 | 기존 연결 | 기존 룰팩과 목표 학기·학기별 한도로 조건부 계획을 생성했다. `credit_cap_below_remaining_credits`, `independent_requirements_remaining`은 합성 학적의 부족 요건과 계획 한도를 반영한다. |
| 로드맵 예외 | 공식 또는 개인 자료 부족 | `prerequisite_or_degree_rule_evidence`, `requirements_or_courses_outside_supported_evidence`, `personal_registration_limit_unverified`에는 대상 분반 선수 조건, 지원 범위 밖 요건, 개인별 수강한도 예외 확인이 필요하다. |
| 시간표 분반·시간 | 기존 연결 | C01·포탈 분반으로 조건부 시간표를 만들고 제약 위반 0건과 저장·재조회를 확인했다. |
| 학년·전공·선수·자격 | 분반 근거 부족 | `official_major_and_other_restrictions`, `official_section_prerequisites`, `official_year_restriction`, `prerequisite_or_degree_rule_evidence`, `academic_exception_unverified`, `prerequisites_unverified`, `registration_eligibility_unverified`에는 대상 분반별 공식 제한과 개인 적용 예외가 필요하다. |
| 강의실·수업 운영 | 일부 자료 부족 | H 자료는 물리 수용 관측이다. `classroom_mapping_unverified`, `delivery_unverified`, `exam_time_unverified`, `nearby_building_transfer_unverified`에 필요한 방·수업 방식·시험 일정·건물 이동 근거는 확인된 분반에만 적용한다. |
| ECO1101 마일리지 | 개발 DB 연결 · 합성 DB 누락 | 2026-2 신촌 01·02·03분반의 기존 개발 DB 공개 관측은 각각 공식 상한 12점이다. 격리 합성 DB의 두 분반에는 상한 관측이 없다. 합성 결과의 `applicable_academic_evidence`를 분반별 상한 누락으로 구체화했으며 총량·상한·자격 제약은 유지했다. |

교무처 공지와 경제학부 우선수강 공지에서 신청 구분을 대조했다. ECO1101 분반 상한의 값은 기존 개발 DB의 공개 관측을 사용했다. [교무처 공지](https://www.yonsei.ac.kr/sc/254/subview.do?enc=Zm5jdDF8QEB8JTJGYmJzJTJGc2MlMkY1OCUyRjk0MzYyNCUyRmFydGNsVmlldy5kbyUzRg%3D%3D) · [경제학부 공지](https://economics.yonsei.ac.kr/economics/community/under_notice.do?articleNo=474879&mode=view)

## 실제 연결 오류

- 상담 결과 렌더러는 시간표의 배열과 마일리지의 분반 상태 객체를 같은 배열로 처리했다. 공식 자료를 사용해 배분이 생성된 직후 화면이 중단되는 현상을 확인했다. 형식을 구분하고 배분 결과의 실제 시간표 분반을 사용하도록 수정했다.
- 저장 배분의 분반별 점수, 고정 및 최소 조건을 불러와 기존 검증 API로 점검하고 기존 조건으로 재배분할 수 있게 연결했다. 기존 공식 자격과 상한 검사는 그대로 적용된다.

## 검증

- 로드맵 저장 HTTP 201, 별도 활성화 HTTP 200, 활성 상태 재조회 True.
- 시간표 저장 HTTP 201, 목록 재조회 True.
- 공식 자료를 사용하는 로컬 마일리지 저장 HTTP 201, 고정·최소조건 True, 저장 조건 UI 복원·재배분 True.
- 최종 소스 일치 Webpack 빌드 True.
- 로컬 개발 DB의 기존 공식 자료는 읽기 전용으로 사용했다. 추가·삭제한 사용자 기록은 이번에 생성한 합성 계정 범위다. 외부 유료 API 호출, 원격 DB 변경, Git push 및 배포는 발생하지 않았다.

FINAL 10에서는 배포 대상에 분반별 상한 관측과 해당 학기 분반 키가 연결됐는지 확인해야 한다. 이번에는 원격 데이터 반영 여부를 확인하지 않았다.

실행 증거는 `artifacts/private/final09-fix-04/`의 브라우저 로그와 범위별 `planning.json`에 있다.
