# Phase 07 연세포탈 수집 검증

## 현재 실행 기준

D53 기준으로 공개 게스트 편람과 공식 대기열의 정상 브라우저 통신은 고정 지연 없이 처리한다. 실행 예산은 기본 120건·180초다. 두 실사이트 환경 플래그와 D26은 필수다. 공식 스크립트가 대기열 진입, 서버 대기, 승인 및 완료를 수행한다. 요청 출처·폼·비로그인 필드 검증과 서버의 접근 거부·요청 제한·챌린지 중단을 적용한다.

D54 기준으로 처음 본 요청은 공식 화면이나 공개 클라이언트에서 호출 목적·출처·값의 성격을 확인한다. 게스트와 로그인 동작, 요청값과 응답 범위를 구분한다. 승인 범위에 든 정상 통신은 원본 흐름을 유지하고 확인된 요청만 허용 규칙에 반영한다. 자체 실행 예산이 먼저 끝나면 작업량과 원인을 확인해 조정한다. 개인 세션 조회나 접근 제한에 걸린 기능은 공식 공개 화면·다운로드 또는 기존 원본을 확인하고, 해당 요청과 독립적인 수집·대조·적재는 계속한다. [전역 결정 D54](DECISIONS.md)

~~~powershell
python -m collectors.yonsei.live_pilot --approval-record D26 --headed --search-economics-2026-2 --also-international
python -m scripts.import_yonsei_live artifacts/private/<capture-dir>/catalogue.json --apply
~~~

브라우저 명령은 정규화한 공개 분반과 원응답 해시를 Git 제외 경로에 저장한다. 스크립트는 해당 캠퍼스의 C01과 대조하고 전용 개발 DB의 비공개 스냅샷에 적재한다. `--apply`를 생략하면 대조 결과만 출력한다. 아래 기록은 이전 정책에서의 실측과 변경 경위를 보존한다. [FAST-FINAL 결과](REMEDIATION_02_FAST_FINAL_REPORT.md)

2023~2026년 정규학기 경제학전공의 양 캠퍼스 개설과목 자동수집을 검증했다. Phase 07은 공식 엑셀, 정규 분반 계획서, 정원 전체 범위 및 배정 성공 기준의 검증이 남아 PARTIAL이다. 합성 HTML의 학기·학과 탐색, 페이지 이동, 분반·계획서 연결과 로컬 DB 검증은 별도 근거다. [수집 가능성 검토](collection_feasibility.md) · [잔여 데이터 실측](REMEDIATION_02_REMAINING_REPORT.md)

- 합성 DOM locator는 `main[data-term][data-department]`, 분반 행, 다음 페이지 토큰, 계획서의 분반 키를 사용한다. 합성 브라우저 컨텍스트에서는 외부 요청과 JavaScript·서비스 워커를 차단한다. [Playwright Python 문서](https://playwright.dev/python/docs/api/class-browsercontext)
- 공통 흐름은 시작과 각 단계의 중지 신호를 확인한다. 인증·429·챌린지는 중지 상태로, 실패·정상 빈 결과는 별도 상태로 기록한다. 일시적 실패 재시도는 1회다. 조회 페이싱, 최대 50개 목록 페이지, 반복 페이지 및 중복 키 검증이 있다. 이전 성공이 하루를 경과한 실패는 오래된 스냅샷으로 표시한다.
- 검증이 끝난 배치만 저장한다. 원본의 변경을 감지할 수 있도록 분반 키와 페이로드 해시를 조합한다. 로컬 합성 배치 첫 적용은 2행, 재입력은 0행이었다. 계획서 근거는 1행에 포함됐고 인증 일반 사용자의 테이블 조회 권한은 없다.

## 과거 정규학기와 공개 집계 표본

과거 학기는 한 게스트 창에서 지정 순서로 조회한다. 양 캠퍼스를 조회할 때는 앞 검색의 공식 대기열 완료를 확인한 뒤 다음 검색을 시작한다. 두 실사이트 환경 플래그는 위 실행과 동일하다.

~~~powershell
python -m collectors.yonsei.live_pilot --approval-record D26 --headed --also-international --max-requests 300 --term 2026-1 --term 2025-2 --term 2025-1 --term 2024-2 --term 2024-1 --term 2023-2 --term 2023-1
python -m collectors.yonsei.live_pilot --approval-record D26 --headed --max-requests 150 --term 2025-2 --mileage-sample
python -m scripts.import_yonsei_live artifacts/private/<capture-dir>/catalogue.json --apply
python -m scripts.import_yonsei_live artifacts/private/<capture-dir>/mileage.json --apply
~~~

`--mileage-sample`은 2025-2 신촌 `ECO1101-01-00`의 학기 목록과 분반 요약을 확인한다. 학생별 순위 요청은 전송 전에 차단한다. 응답 원본 대신 수치, 수집 시각, URL, 원응답 해시만 저장한다. 누락 정원은 NULL이며 마일리지 최솟값은 신청 분포로 적재한다. `--apply`는 항상 전용 로컬 개발 DB를 대상으로 한다.

## 로컬 실행

PowerShell에서 `uv sync --locked --group collector-test`로 선택 테스트 의존성을 설치한다. 로컬 Microsoft Edge가 있는 환경은 `$env:SYLLABUS_TEST_BROWSER = 'msedge'`를 설정하고 `uv run --locked --group collector-test pytest -q tests/test_yonsei_collection.py`를 실행한다. 변수 없이 실행할 경우 브라우저 테스트를 건너뛴다. DB 검증은 [격리 스택](schema_mapping.md)에 마이그레이션을 적용하고 합성 fixture로 만든 SQL만 사용한다.

## 실사이트 승인과 검증

D26의 근거는 사용자 확인이다. 별도 승인 문서나 세부 조건은 제공되지 않았다. 공개 포털, 공개 링크 매핑, 수강편람 진입과 화면 모듈의 HTTP 200을 확인했다. 진입 응답은 비로그인 상태의 화면 셸이며 자체로는 과목 행을 포함하지 않는다. 검색 버튼과 계획서 버튼은 화면 모듈에서 NetFunnel을 거친다. 하위 API를 직접 호출하지 않는다. [연세포탈 공개 진입](https://portal.yonsei.ac.kr/ui/)

이전 Edge 검증은 공개 입력 화면을 확인하기 위해 한 번에 한 요청을 최소 10초 간격으로 처리했다. 성공한 공개 정적 자원은 실행 중 재사용했다. 공식 정원과 과거 결과의 파싱·저장은 Phase 26에서 검토한다.

브라우저 초기화 3회의 GET은 각각 22/12/12회였으며 모두 HTTP 200이었다. 두 번째 실행에서 같은 호스트의 `/com/cnst/PropCtr/findClientDevice.do` 요청을 포착했다. 공개 클라이언트 코드에서 브라우저 유형을 조회하는 경로임을 확인했다. 세 번째 실행에서 브라우저가 생성한 POST 본문이 비어 있지 않아 범위 확인 전 전송을 차단했다. 실제 화면 제어·학기 변경·검색 결과·페이지 이동·계획서·C01 대조는 아직 검증하지 못했다. 기기 확인 요청의 필드 설명이나 운영자가 제공하는 공통정보 전용 조회 경로가 다음 검증에 필요하다.

초기 보완 검증에서 기본 모드와 `--headed`를 각각 실행했다. 두 모드 모두 GET 12건이 HTTP 200이었다. 표준 폼과 JSON 판별로 기기 유형 요청 구조를 확인하지 못해 두 POST를 당시 전송 전에 보류했다. 후속 02-FIX에서 공개 클라이언트의 폼 구조를 확인했다.

공식 대체 경로로 학부대학 공지의 XLSX 링크를 확인했다. 2026-2 신촌 교양 일부의 강의유형과 시간 공지이며 변경 확인은 수강편람으로 안내한다. [공식 교양과목 공지](https://yonseirc.yonsei.ac.kr/uc/notice/student-notice.do?article.offset=10&articleLimit=10&articleNo=15037&mode=view)

## 보완 개발 02 검증과 재개

기본 사전 점검은 외부 요청과 DB 쓰기가 각각 0건이다. 공개 URL 확인은 임시 PowerShell 프로세스의 두 플래그를 명시적으로 켠 실행에서만 한다. 사이트 진단은 등록된 HTML 두 경로를 GET하며, 본문을 저장하지 않고 결과 유형·SHA-256·상태·시각만 출력한다. 브라우저 검증과 같은 실행 잠금을 쓴다. 실행 중 `Ctrl+C`로 중단하면 잠금을 정리한다.

```powershell
python -m collectors.yonsei.public_probe portal-entry economics-curriculum
$env:ENABLE_YONSEI_COLLECTION = '1'
$env:ENABLE_LIVE_COLLECTION = '1'
try {
    python -m collectors.yonsei.public_probe portal-entry economics-curriculum --live --approval-record D26 --max-requests 2 --max-seconds 42
} finally {
    Remove-Item Env:ENABLE_YONSEI_COLLECTION, Env:ENABLE_LIVE_COLLECTION
}
```

2026-12-01의 초기 진단에서 두 응답 모두 HTTP 200이었다. 진입 화면은 셸이었고 학부 페이지는 과목 정의 44건을 제공했다. 이 실행은 실분반과 계획서 응답을 확보하기 전의 기록이다. 수집 배치는 한 학기·한 학과·한 페이지부터 검증하며, 전체 검증이 끝난 배치로 최신 개설 상태를 갱신한다. 조회에서 빠진 행만으로 폐강을 판정하지 않는다. [02 결과와 다음 배치 기준](REMEDIATION_02_REPORT.md)

보관 원본은 `python -m scripts.inspect_yonsei_archive --help`의 로컬 경로 인자를 사용한다. 서울·경제학부·2026-2가 기본이며 과목과 분반으로 좁힐 수 있다. `--baseline`은 두 보관 편람의 차이를 집계한다. `--syllabus`는 보관 PDF를 분반에 연결한다. 이 명령의 외부 요청과 DB 쓰기는 모두 0건이다.

## 02-FIX 및 UI-FIX 검증 이력

공개 `user-modules.js`의 화면 초기화 코드에서 기기 유형 요청의 기본 메뉴·프로그램 필드를 확인했다. 02-FIX는 마지막 구분자가 붙은 폼과 공개 메뉴·프로그램 필드, 브라우저 분류가 일치한 원본 요청을 전송했다. 당시 두 요청을 각각 한 번 허용했다. [02-FIX 결과](REMEDIATION_02_FIX_REPORT.md)

추가 실행에서 `findMultiLangList.do`의 eXBuilder 데이터맵과 공통 목록을 연속 검증했다. 사용자 Edge InPrivate 실측 이후 초기 학기 조회 뒤 빈 `columnList`와 공개 편람 메타데이터가 일치하는 `findMyGLIOList.do` 게스트 요청을 검증했다. 당시 검색 진단은 40건·420초 한도와 게스트 요청 1건 제한을 적용했다. [당시 검증 기록](REMEDIATION_02_FINAL_REPORT.md)

02-UI-FIX에서는 공개 입력 라벨, 키 입력과 표시값, `aria-controls`로 eXBuilder 위젯을 확인했다. 당시 구분·대학·학과 조회에는 각각 3·3·1회 상한이 있었다. 실패 진단은 `artifacts/private/yonsei-ui-*/`에 생성한다. 같은 게스트 창의 수동 확인 인자 `--assist-seconds 60`은 요청 정책을 계속 적용할 수 있는 UI 실패에서 전체 실행 상한 안에 시작한다. [02-UI-FIX 검증 기록](REMEDIATION_02_UI_FIX_REPORT.md)

02-UI-FIX는 `2026년 2학기·신촌·상경대학·경제학전공`과 `조회` 클릭을 확인한 뒤 대기열 요청에서 보류됐다. FAST-FINAL에서는 D53을 적용해 공식 대기열 승인과 완료, 신촌·국제 개설과목 응답을 확인했다. [UI-FIX 실측](REMEDIATION_02_UI_FIX_REPORT.md#최종-실사이트-검증) · [FAST-FINAL 실측](REMEDIATION_02_FAST_FINAL_REPORT.md)

## 공식 보관 원본의 개발 DB 적재

`python -m scripts.import_yonsei_archive --dictionary artifacts/private/phase04_catalog.json`은 `SOURCE_DATA_DIR`에서 C01·C02~C11을 읽고 집계만 출력한다. 전용 개발 DB에 넣을 때 `--apply`를 추가한다. 과목 사전 옵션은 A01 과목명 차이 기록에 사용한다. 원본 해시·분반 키·계획서 해시로 동일 입력의 중복을 방지하며, 데이터는 검수 대기 상태로 적재한다. 실사이트 갱신은 이 명령과 독립된 절차다.

## 02-FIX 수동 확인 절차

1. Edge InPrivate 또는 Chrome 시크릿 창에서 로그인 없이 공식 `수강편람조회`를 연다. 공개 진입 화면에서 로그인, CAPTCHA 또는 접근 제한이 표시되면 그 시점의 상태만 기록하고 중단한다. [공개 수강편람](https://underwood1.yonsei.ac.kr/com/lgin/SsoCtr/initExtPageWork.do?link=handbList&locale=ko)
2. 화면이 열리면 학년도 `2026`과 `2학기`, `학부(신촌)` 또는 서울캠퍼스에 해당하는 공개 분류, `상경대학`, `경제학전공` 또는 `경제학부`를 선택한다. 화면에 표시되는 이름을 사용한다. `조회`를 한 번 누르고 결과 유무와 분반 수를 확인한다.
3. 2026-2 서울 경제학부의 공식 엑셀은 C01로 확보했다. 파일 기반 검증에는 기존 C01·C02~C11을 사용한다. 이후 시점의 실제 조회 결과를 대조할 때만 새 관측의 시각과 범위를 기록한다.
4. 네트워크 비교가 필요하면 공개 창에서 `F12`의 `Network` 탭을 열고 `Preserve log`를 끈 상태로 새로고침한다. 공개 조회 동작 한 번을 수행한 뒤 관련 행에서 **요청 메서드, 경로에서 쿼리를 뺀 부분, HTTP 상태, `Content-Type`, 폼의 필드 이름**만 새 문서에 직접 적는다. `Payload` 값은 옮기지 않는다. 폼으로 표시되지 않으면 표시 형식만 적는다. 쿠키, 인증 헤더, 세션 값, 전체 URL 쿼리, 원본 HAR 및 전체 DevTools 캡처는 공유하지 않는다. 화면 캡처가 필요하면 검색 필터와 공통 결과만 남긴다.
