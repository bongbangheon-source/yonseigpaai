# Phase 12 YBIGTA 구조 참고와 승인 범위

YBIGTA 공개 프로젝트는 Kotlin/JVM 수집 모듈에서 브라우저 수집과 저장을 다루고 별도의 분석 파이프라인에서 수집 데이터를 사용한다. README와 Gradle 구성에서 Selenium, Jsoup, MongoDB를 확인했다. 해당 프로젝트의 로그인·주기 설명은 그 프로젝트의 기록이다. 수집 클래스의 현행 동작은 검증 범위 밖이다. [공개 README](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer) · [수집 모듈](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer/tree/main/scraping/everytime-scraping) · [Gradle 구성](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer/blob/main/scraping/everytime-scraping/build.gradle.kts)

공개 루트에서 재사용 라이선스를 확인하지 못했다. 내부 코드·데이터·모델은 재사용하지 않고 브라우저·파서·저장을 분리하는 구조만 참고했다. 로그인 흐름, 과거 세션과 비공개 API는 이 프로젝트의 자동화 경로에 포함하지 않았다. [기존 수집 가능성 검토](collection_feasibility.md)

| 확인 항목 | 현재 상태 |
|---|---|
| 운영자 근거와 프로젝트 실사이트 승인 | 에브리타임 승인 미확인. 연세포탈 D26은 별개다. |
| 검색·상세·추가 로딩 및 시기별 조회 | 합성 페이지로 재현. 현재 실사이트 DOM, 이용 조건, 과거 학기 제공 범위 미확인. |
| 수집 영역과 빈도·보관 기한 | 제공자별 조건 확인 전 live OFF. 계정 쿠키·토큰 저장 경로 없음. |
| 강의평·게시글 원문 및 작성자 저장 | 공개 저장·배포 근거 미확인. 합성 스테이징은 구조화된 수치·주장 필드만 보관한다. |
| 외부 AI 전송·학습·대량 실행 | 별도 승인 미확인. 개발 및 검증 경로에서 비활성. |

PoC는 `FixtureBrowser`로 요청과 이동을 재현한다. JavaScript와 네트워크를 차단한 브라우저에서 합성 HTML만 처리하며, 검색 범위와 상세 식별자를 확인한다. 일시 실패는 한 번 재시도한다. 인증·429·접근 거부·챌린지, 반복 페이지 및 취소는 배치 완료 전에 중단한다. [Playwright 라우팅](https://playwright.dev/python/docs/network)
