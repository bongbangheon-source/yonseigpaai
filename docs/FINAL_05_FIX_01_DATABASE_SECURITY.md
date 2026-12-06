# FINAL 05 FIX 01 · DB 권한 및 서버 전용 검산

## 권한 변경

| 경로 | 기존 | 수정 |
|---|---|---|
| authenticated 계획 INSERT | 범위가 제한된 열에 허용 | 테이블 생성 정책과 열 권한 제거 |
| authenticated 계획 UPDATE | 거부 | 거부 유지 |
| authenticated SELECT·DELETE | 소유 row에만 허용 | 소유 row에만 허용 |
| anon 계획 및 workspace | 제한 | 제한 유지 |
| authenticated 선택 RPC | 소유권 및 리비전 대조 | 이전 함수 제거 |
| service_role 계획 쓰기 | 직접 테이블 쓰기 없음 | 원자적 검산 저장·활성화 함수만 실행 |
| 검산 증명 | 서버 전용 기록 없음 | private 기록에 대한 사용자 읽기·쓰기 권한 없음 |

사용자 JWT로 확인한 소유자와 학적·공식 자료 버전을 서비스 전용 경로에 전달한다. 일반 사용자용 DB 요청 헤더와 검산 쓰기 헤더를 분리했다. 프런트엔드 환경에서 서버 키를 제거한다. dev 런처는 전용 루프백 스택의 기존 키를 API 자식 프로세스에 전달한다.

[검산 마이그레이션](../supabase/migrations/20261206000500_student_roadmap_validation.sql) · [StudentStore](../apps/api/student_store.py) · [격리 DB 권한 검사](../supabase/tests/database/020_student_roadmap_versions.test.sql)
