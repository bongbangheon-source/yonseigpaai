# 보완 16 통합 검증과 복구

## 검증 실행

공식 공통자료는 전용 개발 DB의 기존 스냅샷을 이용한다. 보호된 개인 원본은 로컬에서 읽기 전용으로 열고 비교 결과만 저장한다. 인증·DB·브라우저 검증에 합성 계정을 사용하며 실제 개인정보를 임시 DB나 브라우저 테스트에 넣지 않는다. 전용 개발 DB를 리셋하지 않는다.

~~~powershell
$python = '.\.venv\dev\Scripts\python.exe'
$env:SUPABASE_HOME = (Resolve-Path .local/supabase-cli).Path
$env:TRANSFORMERS_OFFLINE = '1'
$env:HF_HUB_OFFLINE = '1'
& $python -m scripts.local_supabase test-db
& $python -m scripts.verify_remediation16_academics
& $python -m scripts.verify_personal_roadmap
& $python -m scripts.verify_personal_timetable
& $python -m scripts.evaluate_remediation16_agent --freeze
& $python -m scripts.evaluate_remediation16_agent
& $python -m scripts.evaluate_official_knowledge
& $python -m scripts.evaluate_official_knowledge --remediation16
~~~

Edge 회귀는 설치된 `msedge`, 기존 test stack과 전용 개발 stack을 사용한다. [환경변수와 실행 명령](development.md)

`REM16_BROWSER_METRICS=1`에서 `tests/test_academic_chat_browser.py`를 실행하면 합성 대시보드와 공식 카탈로그의 반복 표시 시간 및 합성 화면을 pytest 임시 경로에 기록한다. 기존 Edge 환경 변수를 함께 설정한다.

## 보안과 동시성

API와 pgTAP에서 비로그인, 소유자/다른 소유자, 등록 전 미리보기, 확인 후 쓰기, 구버전 수정, 개인 Storage, 제한된 관리자 권한을 검증한다. 저장된 신입생 전략은 이름만 수정할 수 있다. 브라우저의 두 요청이 같은 수강 설정 버전을 제출할 때 한 요청의 수정만 반영되는지 확인한다. 공개 마일리지 RPC는 소수 집계에서 신청 인원과 관련 통계 네 항목을 가린다. Agent 평가에서는 권한 밖 요청의 도구 호출과 쓰기가 발생하지 않는지 별도로 비교한다.

## 성능

~~~powershell
& $python -m scripts.benchmark_remediation16
~~~

인증된 TestClient와 기존 루프백 DB를 사용한다. 독립 Python 벤치마크 프로세스에서 공식 조회·학점·졸업·신청 절차는 각각 50회, 계산량이 많은 시간표와 공동 배분은 각각 20회 반복한다. 가벼운 조회는 1·2·5·10·20·30·50 동시 실행, 무거운 계산과 혼합 요청은 1·2·5 동시 실행을 측정한다. 약 300초 동안 조회·학점·공동 계산을 반복해 워커 RSS와 오류 추이를 확인한다. 실행 간격과 표본은 스크립트에 고정돼 있다. API 응답 시간은 DB 및 앱 계산을 포함한다. CPU는 논리 코어 하나를 기준으로 정규화했다. 브라우저 왕복 지연, 운영 트래픽 및 DB 컨테이너의 자원 사용량은 별도 지표다.

## 격리 복원

~~~powershell
& $python -m scripts.verify_remediation16_restore
~~~

확인된 격리 테스트 DB와 재사용 가능한 로컬 PostgreSQL 이미지를 사용한다. Vault 테이블 데이터가 제외된 백업을 외부 리스너 없이 실행하는 임시 DB에 복원한다. 합성 계정의 설정·전략, 마이그레이션, 소유자·대조 사용자 읽기와 익명 역할을 확인한다. 스크립트 소유 임시 자원은 종료 시 정리한다. 실제 운영 복원에서는 원본 보호 범위, PostgreSQL 확장, 관리 역할 소유권, 인증·Storage 바이트 및 애플리케이션 재기동을 별도로 점검한다.

실행 수치와 미검증 범위는 [보완 16 결과](REMEDIATION_16_REPORT.md)에 기록한다.
