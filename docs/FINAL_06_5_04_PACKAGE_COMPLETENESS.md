# FINAL 06.5-04 · 실행 패키지 구성

기존 ZIP 누락 4개를 확인했다. 재현 범위에 supabase/config.jsonc, supabase/seed.sql, supabase/development_seed.sql, supabase/supabase.lock과 migrations 및 테스트를 포함한다. 잠금 파일은 컨테이너 이미지 버전과 가능한 digest를 제공한다. 프로젝트의 실제 .env나 설치된 venv, 보호 학생 원본은 사용하지 않는다.

LEVEL 1 표준 라이브러리 검산, LEVEL 2 잠금 환경과 제품 코드, LEVEL 3 격리 DB·API, LEVEL 4 실제 브라우저의 통과 여부를 개별 기록한다.
