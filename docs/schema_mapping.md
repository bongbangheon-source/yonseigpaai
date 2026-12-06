# Phase 03 스키마 매핑 및 로컬 검증

[논리 설계](DATABASE_DESIGN.md) §3·§4의 핵심 모델을 세 개의 순차 마이그레이션으로 구현했다. 로컬 서비스 이미지는 `supabase/supabase.lock`의 다이제스트로 재현한다.

| 마이그레이션 | 구현 범위 |
|---|---|
| `20261130030100_foundation.sql` | `extensions.vector`, 기관·캠퍼스·학과·학기, `private`의 출처·수집 권한·로그·수집 배치·검수 큐. 공통 기관 데이터는 읽기 전용이며 운영 테이블은 서버 권한만 허용한다. |
| `20261130030200_academic_catalog.sql` | 교과목·분반, 버전과 코호트를 가진 졸업 규칙·요건 트리. 교과목과 분반에는 검증된 행 및 표시용 열만 허용한다. 규칙 원본과 locator는 서버에서 읽는다. |
| `20261130030300_student_security.sql` | 프로필·전공·업로드·과목 이력·인증·진단의 소유자 RLS, `student-imports` 비공개 버킷과 사용자 폴더 정책. 진단 결과는 서버가 쓰고 소유자가 읽는다. |

복합 FK로 학과·캠퍼스·학기·과목의 기관을 맞춘다. 개인 기록은 부모의 프로필·사용자 쌍을 참조하며, 특정 업로드와 연결된 행은 업로드의 프로필·사용자도 일치해야 한다. DB에서 UUID와 문자열 분반/실습 번호, 정확한 수치형 학점, 학기·버전 유니크 제약을 사용한다. 파서와 규칙 엔진은 미확인 상태를 별도로 처리한다.

브라우저에는 공개 키와 사용자 토큰만 제공한다. `service_role`은 서버 전용이며 RLS를 우회할 수 있으므로 사용자 요청은 사용자 권한으로 실행한다. 관리자 공통 데이터 쓰기와 Auth 관리 기능에만 적절한 서버 권한을 부여한다. `private` 스키마는 Data API에 노출하지 않는다. Storage 정책은 `student-imports/<auth.uid()>/...`의 인증 소유자만 직접 읽고 쓰게 한다. 버킷은 PDF·CSV·XLSX·PNG·JPEG를 최대 10MiB까지 허용한다. 실제 파일 내용 검사와 보관 만료 흐름은 Phase 08 범위다.

`packages/contracts/phase03.ts`는 후속 `/v1` 구현에서 사용할 공통 응답, 근거, 오류, 분반과 업로드 타입을 정의한다. 학점 소수의 정밀도를 유지하도록 계약에서는 문자열로 표현한다. 계획서·시간표·정원, 규칙 엔진, 추천·RAG·계획 등은 기존 Phase에서 확장한다. pgvector 열의 차원과 인덱스는 임베딩 모델 선정 단계의 결정이다.

## 격리된 재현 절차

Docker Desktop의 로컬 Linux 엔진과 Supabase CLI 3.4.0을 사용한다. 기존 프로젝트와 별도로 작업 디렉터리를 만들고 `.env`, 링크 정보, 실제 자료를 복사하지 않는다. 이 버전의 기본 백엔드는 Windows에서 사용자 지정 브리지에도 테스트 포트를 전체 인터페이스에 공개했다. 저장소 설정은 루프백 리스너를 사용하는 로컬 stack 백엔드를 선택한다. [Supabase CLI 로컬 스택 문서](https://github.com/supabase/cli/blob/develop/apps/cli/docs/stack-commands.md)

```powershell
npm.cmd install --prefix .venv/supabase-cli --no-audit --no-fund --save-exact supabase@3.4.0
$cli = (Resolve-Path .venv/supabase-cli/node_modules/@supabase/cli-windows-x64/bin/supabase.exe).Path
$phaseRoot = (New-Item -ItemType Directory -Force .venv/phase03-stack).FullName
$phaseSupabase = Join-Path $phaseRoot 'supabase'
New-Item -ItemType Directory -Force $phaseSupabase | Out-Null
Copy-Item supabase/config.jsonc,supabase/supabase.lock,supabase/seed.sql $phaseSupabase
Copy-Item supabase/migrations,supabase/tests $phaseSupabase -Recurse -Force
$env:SUPABASE_HOME = (New-Item -ItemType Directory -Force .venv/supabase-home).FullName
$env:SUPABASE_TELEMETRY_DISABLED = '1'
$env:SUPABASE_EXPERIMENTAL_STACK = '1'
& $cli stack start --experimental --eager --workdir $phaseRoot | Out-Null
& $cli test db --workdir $phaseRoot
npm.cmd --prefix apps/web run build
python scripts/check_phase03_http.py --cli $cli --workdir $phaseRoot
```

CLI 상태의 JSON은 API와 DB가 루프백에 있는지 확인하는 데 사용한다. 상태 전체를 로그로 출력하면 로컬 비밀 키도 출력되므로 키는 테스트 프로세스에서만 사용한다. `db reset`은 기존 데이터가 없는 전용 합성 스택의 재현 테스트에만 사용한다. `migration list`로 파일/적용 이력을 대조하고, `migration up`으로 신규 마이그레이션만 적용한다. 이 명령들은 CLI 3.4.0에서 로컬이 기본 대상이다. 명시적 `--workdir`로 위의 테스트 디렉터리를 지정한다.

## 업그레이드와 복구

적용된 마이그레이션 파일은 유지하고 변경 사항을 다음 버전 파일에 추가한다. 새로운 버전은 깨끗한 로컬 DB와 이전 버전의 합성 데이터에서 먼저 검증한다. 오류 복구는 이전 성공 버전 또는 로컬 백업을 별도 스택에 복원해 확인하고, 실제 데이터 보존이 필요하면 후속 보정 마이그레이션을 사용한다. 기존 데이터베이스를 지우는 절차에는 별도 승인이 필요하다. 로컬 검증이 끝나면 `supabase stop --workdir $phaseRoot`로 해당 스택만 종료한다.
