# Phase 00 수집 가능성 검토

Phase 00은 공개 문서와 로컬 화면 표본을 검토했다. Phase 07에서 연세포탈 공개 경로 검증을 시작했다. [실행 기록](yonsei_collection_runbook.md)

| 대상 | 확인한 근거 | 권한 및 실행 상태 |
|---|---|---|
| 연세포탈 공통 데이터 | 공식 포탈 수강편람 경로와 대학 공지, 로컬 C01·G01/G02를 확인했다. [연세포탈](https://portal.yonsei.ac.kr/ui/) · [연세대 수강신청 안내](https://universitycollege.yonsei.ac.kr/uc/guidance/register.do) | 운영자 자동 조회·수집 승인과 프로젝트 실행 승인을 사용자 확인으로 기록했다(D26). 과목·분반·교수·학점/이수구분·시간/강의실·계획서·정원·수강신청 공통정보·과거 공통 결과가 승인 대상이다. 세부 조건 문서는 미제공이다. 재배포·AI 전송·학습은 미확인이다. |
| 연세포탈 개인 학사정보 | B01/B02 및 G12에는 사용자 소유 데이터가 포함될 수 있다. 개인정보처리방침은 기관의 처리 범위를 안내한다. [연세대 개인정보처리방침](https://www.yonsei.kr/sc/309/subview.do) | 개인 포탈 로그인 자동화는 제품 범위 밖이다. B01/B02는 사용자 업로드 경로의 로컬 검증에만 사용한다. |
| 에브리타임 | D/E/F의 로컬 표본과 YBIGTA README의 과거 강의평 로그인 요건을 확인했다. 공식 약관·이용규칙 페이지는 문서 제목까지만 확인했고 본문은 조회 결과에 나타나지 않았다. [서비스이용약관](https://everytime.kr/page/serviceagreement) · [커뮤니티 이용규칙](https://everytime.kr/page/rules) | 현행 인증 구간과 자동수집·저장·원문 재배포·외부 AI 전송·학습 권한 미확인. 실사이트 PoC `BLOCKED`, 합성 fixture 검증 가능. |
| YBIGTA 참고 코드 | 공개 `main`의 파일 목록과 README에서 라이선스 표기를 찾지 못했고 루트 `LICENSE` 조회는 404였다. [YBIGTA 저장소](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer) · [GitHub 라이선스 안내](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/licensing-a-repository) | 코드·데이터·모델별 재사용 권한 미확인. 설계 참고와 독립 구현 원칙(D02/D07/D11)을 적용한다. |

## YBIGTA 구조와 프로젝트 적용 범위

- `scraping/everytime-scraping`은 Gradle의 Kotlin/JVM 모듈이다. Selenium, Jsoup, MongoDB 드라이버와 테스트 의존성을 확인했다. README의 과거 실행 방식과 빈도는 당시 프로젝트 설명이다. 개별 크롤러 클래스의 동작과 현행 사이트 호환성은 미검증이다. [크롤러 디렉터리](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer/tree/main/scraping/everytime-scraping) · [Gradle 구성](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer/blob/main/scraping/everytime-scraping/build.gradle.kts)
- README는 `ds/topic_modeling`에서 LDA로 주제를 찾고, 대표 문장과 코사인 유사도로 라벨 후보를 선별한 뒤 GPT 라벨링과 KoBERT 분류를 적용했다고 설명한다. 강의·주제별로 묶어 ChromaDB에 적재하고 검색 결과를 LLM으로 요약한다. 이 프로젝트는 D07과 PRD의 독립 구현, pgvector, 결정론적 계산 엔진을 따른다. [YBIGTA README](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer#readme)

## 화면 표본에 근거한 DOM 검증 계획

PNG 25개의 로컬 OCR에서 화면별 단어 신호만 확인했다. 아래 접근성 역할·레이블과 요소 범위는 합성 HTML fixture에서 검증할 후보이다. 실제 selector, DOM·iframe·페이지 이동 구조와 현재 화면 동작은 미확인이다.

| 자료 및 화면 | locator 후보 | 검증할 조건 |
|---|---|---|
| C01 및 C02–C11, 포탈 수강편람·계획서 | 학기·캠퍼스 필터의 레이블, 검색 버튼 역할, 분반 키를 포함한 결과 행, 행 내부 상세 링크 | 조회 조건 일치, 한 분반 키당 한 행, 폐강 상태, 빈 결과와 지연 렌더링 구분, 다른 분반 계획서 연결 탐지, 출력 식별 정보 제거 |
| D01/D04 및 D06–D08, 에타 검색·강의평 | 검색 입력의 레이블, 강의명·교수명 결과 묶음, 상세 화면의 누적 집계와 개별 평가 목록 | 동명 과목과 공동강의, 분반 매핑 검수, 별점·수강학기 미표기, 빈 상태, 페이지 또는 지연 로딩 끝, 누적·개별 표본 중복 금지 |
| E01–E03, 에타 시간표·강의 상세 | 학기 선택기, 강의 검색 결과와 상세 패널, 등록 인원 레이블 | 학교·학기·분반 일치, 숫자 미표기와 0 구분, 스냅샷 시점 및 신청 단계 미확인 처리 |
| F01–F04, 에타 게시판 검색 | 검색 입력, 게시판 범위 표시, 결과 목록과 각 카드의 제목·시각 | 전체/게시판 검색 구분, 중복 카드, 질문·경험담·주장 분리, 식별 가능 문구와 원문 배제 |
| G07–G11, 포탈 과거 배정 결과 | 결과 표의 열 제목, 학기·분반·신청 단계 및 정원 그룹 표시 | 신청 최소점과 실제 성공컷 구분, 정원 그룹과 결과 행의 맥락 일치, 소수집단 억제, 개인 G12는 수집 경로에서 제외 |

## 실행 판단

- Phase 07·12의 실사이트 PoC는 운영 주체가 승인한 접근 범위와 프로젝트 사용자 승인에 의존한다. 제공자·페이지·항목·목적·인증 조건·요청 빈도·보존 기간과 원문 저장·재배포·AI 전송·학습의 허용 여부를 각각 기록한다. 승인 전 실사이트 실행은 기본 OFF다.
- 허용 경로에서 401/403, 인증 만료, CAPTCHA, 429, 접근 조건 변경이 감지되면 중단한다. 허용된 일시 오류만 제한 재시도하고 관리자 검수에 남긴다. 로그인 화면 전환·DOM 변경·페이지 일부 누락·키 충돌은 이전 성공 스냅샷과 다른 상태로 기록한다. 사용자 쿠키·토큰·세션·원문은 결과 및 로그에서 제외한다.
- 확보 자료는 허용 범위의 로컬 분석과 합성 fixture 설계에 활용한다. 운영자 승인, YBIGTA 라이선스, 실제 DOM 확인이 필요한 항목은 D11 및 해당 구현 Phase로 넘긴다.
