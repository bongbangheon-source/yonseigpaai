# FINAL 09 FIX 03 결과

**PARTIAL. FINAL 10 진입 기준 미충족.**

## 작업 결과

- 로그인 상태의 중복 공통 헤더 제거, 계정 메뉴에 학사 프로필 선택과 로그아웃 통합, 미등록 학사 요약 축소, 졸업요건 세부사항 접기, 상담 화면 내부 BASIC 배지 제거.
- 시간표 응답의 최상위 분반을 읽어 기존 주간 시간표 구성 요소에 연결했다. 분반·시간 데이터는 실제 응답에 있는 항목으로 구성한다.
- 파일과 질문을 한 번에 제출하면 기존 계산 도구를 호출한다. 첨부에 실제 수강 기록이 있으면 잠정 GPA를 계산하며, 적용 졸업 유형을 선택하면 첨부 수강 내역 기준 졸업요건 진단을 요청한다. 학점취득현황이 있으면 기존 대조 기능으로 넘긴다.
- 첨부 자료는 현재 상담에서 후속 질문에 사용하며 학적 확정은 기존 명시 확인을 따른다. 원본 파일과 임시 첨부 데이터를 외부 모델로 전송하지 않는다.
- 요약 전용 B01은 단독으로 실제 수강내역을 대신할 수 없다. 기존 이미지 업로드 파서는 형식을 검증하고 수동 검토 상태를 반환한다. 일반 OCR이나 첨부 기록 기반 솔버 저장 계약은 추가하지 않았다.

## 검증

- Webpack 운영 빌드 최종 소스 일치 및 통과. TypeScript·변경 TSX ESLint·테스트 Ruff 통과. 기존 파일 파서 집중 테스트 4건 통과.
- Edge 확인 5개. 실제 제품 캡처 5/6.
- 단일 워크스페이스와 실제 미등록 대시보드
- 실제 합성 수강 정보가 있는 PNG가 자동 수치를 만들지 않고 수동 검토로 표시됨
- PDF 첨부와 질문을 한 번에 실행하여 잠정 GPA 표시 및 확정 전 학적 미반영
- B01·수강 내역 후속 대조에 실제 졸업 진단 API 호출
- 360×800 모바일 입력창 및 가로 오버플로 검증
- 로드맵·시간표·마일리지 응답: roadmap PARTIAL / 구조화 결과 True, timetable PARTIAL / 구조화 결과 True, mileage PARTIAL / 구조화 결과 False.
- 개인 학적을 사용하는 원격 환경 및 외부 메일 발송은 검증 범위에서 제외했다.

## 남은 장애

- roadmap 공식 근거 및 엔진 사유 prerequisite_or_degree_rule_evidence, credit_cap_below_remaining_credits, requirements_or_courses_outside_supported_evidence, independent_requirements_remaining, personal_registration_limit_unverified
- timetable 공식 근거 및 엔진 사유 official_major_and_other_restrictions, official_section_prerequisites, official_year_restriction, prerequisite_or_degree_rule_evidence, academic_exception_unverified, classroom_mapping_unverified, delivery_unverified, exam_time_unverified, nearby_building_transfer_unverified, prerequisites_unverified, registration_eligibility_unverified
- mileage 공식 근거 및 엔진 사유 applicable_academic_evidence
- 첨부 내역을 활용한 졸업 로드맵은 현재 공식 프로필 기반 저장 및 활성화 계약과 별도의 임시 계획 근거가 필요하다.
- 이미지에서 학정번호·학점·성적 자동 추출은 미지원이다.
- AI 경로에서 생성·저장·복원·활성화 및 마일리지 재배분 전체가 통과해야 한다. 특히 목표 학기 개설 분반, 신촌의 공식 신청 범위·분반별 배분 한도, 실제 자격 근거가 확인되지 않은 경우에는 제한 상태를 유지한다.
- J03 요약 전용 B01 확정, J07 공식 근거 표시, J08–J10, J14, J16, J17의 종단 간 검증과 J19 운영 이메일 인증은 완료로 처리하지 않았다.

## 변경 파일

- `apps/web/app/globals.css`
- `apps/web/app/study/page.tsx`
- `apps/web/app/study/workspace.tsx`
- `apps/web/app/study/academic-chat-reply.tsx`
- `tests/test_final09_fix03_browser.py`
