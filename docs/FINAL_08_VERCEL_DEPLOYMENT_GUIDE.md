# FINAL 08 · Vercel 배포 절차

무료 후보는 Vercel Hobby의 Next.js 및 FastAPI 프로젝트와 기존 Student Supabase다. 학적 파일은 최대 10 MiB까지 private Storage로 직접 전송한다. FastAPI에는 분석할 객체 UUID만 전달한다. 아래 절차는 별도 승인된 합성 Preview에 적용한다. `.example.invalid`는 예시이며 실제 배포 URL과 Student Supabase 대상은 미확정이다.

## 1. 저장소와 프론트엔드

1. GitHub에서 비공개 저장소를 준비한다. 현재 Git 원격은 없다. 승인 후 대상 브랜치와 이력을 확인하고 연결한다. 실제 학생 자료, 원본 폴더, 비밀 환경 파일과 비공개 산출물은 업로드 대상에서 제외한다.
2. Vercel Dashboard → **Add New → Project**에서 저장소를 선택한다. **Root Directory**는 `apps/web`, **Framework Preset**은 **Next.js**, **Install Command**는 `npm ci`, **Build Command**는 로컬에서 검증한 `npm run build -- --webpack`, **Node.js Version**은 `24.x`로 설정한다. 실제 계정 빌드의 Node·npm 조합은 Preview에서 확인한다. [Vercel 모노레포](https://vercel.com/docs/monorepos) · [Node.js 버전](https://vercel.com/docs/functions/runtimes/node-js/node-js-versions) · [Next.js 빌드 설정](https://nextjs.org/docs/app/guides/upgrading/version-16)
3. **Project Settings → Environment Variables → Preview**에 `APP_ENV=production`, `STUDENT_API_ORIGIN=https://api.example.invalid`를 설정한다. 승인된 백엔드의 경로 없는 HTTPS 주소를 사용한다. 기존 rewrite가 브라우저의 `/api/v1/*`를 백엔드의 `/v1/*`로 전달한다. 로컬 개발은 기존 루프백 기본값을 사용한다.
4. **Project Settings → Deployment Protection**에서 합성 Preview 접근을 제한한다. 별도 백엔드 주소를 사용하면 직접 접근 제한과 서버 간 rewrite 전달도 검증한다. Hobby Standard Protection의 범위에는 Production 도메인이 빠진다. 운영 도메인 연결은 공개 승인 이후에만 한다. [Deployment Protection](https://vercel.com/docs/deployment-protection)

## 2. Hobby FastAPI 프로젝트

Vercel Dashboard → **Add New → Project**에서 같은 비공개 저장소를 선택한다. **Root Directory**는 저장소 루트, **Framework Preset**은 FastAPI다. Vercel의 기본 Python 설치·빌드 설정과 `pyproject.toml`의 3.12 범위, `uv.lock`, `apps.api.main:app`를 사용한다. OR-Tools는 잠금 버전을 그대로 운영 의존성으로 분류했다. Torch·Transformers, 개발 패키지와 모델 원본을 함수에 포함하지 않는다. 실제 산출물의 크기, 시작 메모리, 실행 시간과 `/ready`를 확인한다. Large Functions는 일반 Python 패키지 한도를 실제 초과하고 해당 Hobby 프로젝트의 적용 가능성을 확인하는 경우에만 검토한다. [FastAPI 배포](https://vercel.com/docs/frameworks/backend/fastapi) · [Functions 제한](https://vercel.com/docs/functions/limitations)

Vercel Hobby와 기존 Supabase의 무료 범위 안에서는 인프라 추가 비용 예상은 월 USD 0이다. 실제 대상 프로젝트의 요금제 및 Storage·전송 한도, SMTP와 운영 백업 비용은 확인해야 한다. BASIC 유료 모델 호출은 0이다. [Vercel 가격](https://vercel.com/pricing) · [Supabase 가격](https://supabase.com/pricing)

## 3. Student Supabase와 운영 사전 점검

| 배치 | 환경변수 |
| --- | --- |
| 웹 Preview 빌드 | `APP_ENV=production`, `STUDENT_API_ORIGIN` |
| FastAPI Preview 서버 | `APP_ENV=production`, `STUDENT_SUPABASE_URL`, `STUDENT_SUPABASE_PUBLISHABLE_KEY`, 서버 전용 `STUDENT_ROADMAP_SERVICE_KEY`, `LLM_MODE=BASIC`, `ENABLE_EXTERNAL_AI_PROCESSING=false` |
| 메일 경로 검증 후 API | `AUTH_PASSWORD_RECOVERY_ENABLED=true` |

FastAPI는 Auth·Data API를 HTTPS로 호출한다. PostgreSQL DSN과 앱 내 DB 풀이 필요 없다. 마이그레이션·백업의 DB 연결은 운영자 전용이다. `STUDENT_ROADMAP_SERVICE_KEY`는 웹, `NEXT_PUBLIC_*`, 브라우저, Git 및 로그에 두지 않는다.

1. Supabase Dashboard의 **Project Settings → API Keys**, **Database → Migrations**, **Storage**, **Authentication → Users**에서 승인된 운영자가 프로젝트 대상, 실제 스키마 및 데이터 존재 여부를 읽기 전용으로 확인한다. 기존 클라우드 URL이 Student 프로젝트라는 근거는 확보되지 않았다.
2. 현재 44개 로컬 마이그레이션과 원격 적용 목록을 대조한다. 새 `20261206000700_student_import_staging.sql`은 기존 `student-imports` 버킷의 `<user UUID>/staging/<object UUID>` 객체 업데이트를 금지한다. 사용자 소유 접두어 RLS와 버킷의 10 MiB·MIME 제한을 유지한다. 미적용 SQL, 영향과 복구 계획을 승인받은 뒤 별도 합성 스테이징에서 검증한다. 운영 seed나 초기화를 실행하지 않는다.
3. 승인된 공식 학사규칙·카탈로그·RAG 공통 자료만 이관한다. 출처·학기·해시·중복과 조회 결과를 대조한다. 보호 학적·원본, 재배포 권한 미확정 자료는 이관하지 않는다. private Storage와 타 계정 차단을 점검한다.
4. **Authentication → URL Configuration**에서 `Site URL`과 Redirect URLs를 실제 승인된 Preview 웹 주소와 경로로 설정한다. 현재 앱은 비밀번호 로그인·복구 OTP를 사용한다. 가입 확인을 켠 경우 이메일 확인 후 로그인도 검증한다. **Authentication → Emails**에서 승인된 SMTP와 복구 코드 템플릿을 준비하고 검증 후 복구 플래그를 켠다. 새 OAuth 콜백은 필요하지 않다.
5. 학적 삭제는 기존 소유자 API를 사용한다. 계정 삭제는 운영자 신원 확인, 소유 Storage 객체 삭제, Auth 계정 삭제, 이전 접근 차단 및 다른 계정 보존 확인 순서다. 개인정보처리방침, 로그·백업 보존과 삭제 요청 처리 기한은 공개 전에 확정한다. [Supabase 운영 체크리스트](https://supabase.com/docs/guides/deployment/going-into-prod) · [Auth Redirect URLs](https://supabase.com/docs/guides/auth/redirect-urls)

운영 웹의 `APP_ENV=production`은 직접 업로드를 선택한다. 로컬 웹은 기존 API를 기본 사용하며 `NEXT_PUBLIC_STUDENT_STORAGE_UPLOAD=1`로 직접 업로드 검증을 선택할 수 있다. 브라우저는 사용자 access token과 publishable key로 직접 쓰며 Vercel을 통해 원본을 전송하지 않는다. 분석 경로는 고정 버킷에서 사용자 토큰으로 파일을 읽는다. 종료 시 정리를 시도하고 다음 업로드 시작 시 그 사용자의 24시간 지난 임시 객체 최대 20개를 정리한다. 탭 종료·인증 만료 후 돌아오지 않는 계정의 잔류 객체는 운영자가 Storage API로 삭제하도록 Preview 전에 책임과 실행 주기를 정한다. Storage 메타데이터 행을 SQL로 지우지 않는다. [Storage 업로드](https://supabase.com/docs/guides/storage/uploads/standard-uploads) · [Storage 삭제](https://supabase.com/docs/guides/storage/management/delete-objects)

## 4. Preview 확인과 롤백

합성 Preview에서 `/health`, `/ready`, 로그인과 복구, 웹 경유 학적 PDF·이미지 업로드 경계, GPA·A13·로드맵·BASIC 상담, 개인화, 계획 저장·복원, 과목 검색·추천·시간표, 격리 및 삭제를 확인한다. 직접 백엔드 접근, 사용자별 요청 제한, 오류 로그의 키·학적 미포함도 확인한다. 로드맵 대기열은 프로세스별이다. B01 미확인 범위와 미래 개설의 불확실성은 그대로 표시한다.

문제가 생기면 Preview 접근을 닫고 Vercel **Deployments**에서 승인된 이전 웹·API 버전과 대응 환경을 복구한다. DB 변경이 있었다면 승인된 DB·Storage 복구 계획을 적용한다.

재개 순서는 **비공개 GitHub 대상 선정 → 기존 Student Supabase 대상 및 원격 정책 확인 → 마이그레이션 승인 → 보호된 합성 Preview 승인 및 검증**이다. 실제 인증정보는 각 서비스 Dashboard에서만 입력한다.
