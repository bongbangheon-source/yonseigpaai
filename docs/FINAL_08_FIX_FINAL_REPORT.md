# FINAL 08 FIX · 무료 배포 업로드 차단 해소

**업로드 차단은 로컬에서 해소했다. Vercel Hobby 백엔드는 `VERCEL_BACKEND_CONDITIONAL`이며 실제 Preview는 `PREVIEW_DEPLOYMENT_NOT_RUN`이다.** 합성 Edge에서 5 MB가 넘는 PDF를 private Storage로 전송하고 FastAPI 분석 요청에 객체 UUID만 담는 것을 확인했다. 업로드 계약은 10 MiB다. [배포 가이드](FINAL_08_VERCEL_DEPLOYMENT_GUIDE.md)

## 변경 범위

| 파일 | 변경 |
| --- | --- |
| `apps/web/app/study/page.tsx`, `apps/web/next.config.ts` | 운영 직접 업로드, 전송·분석 요청 취소, 임시 객체 정리. 로컬 기본 업로드 유지. |
| `apps/api/student_routes.py`, `apps/api/student_store.py` | 인증된 프로필로 경로를 구성하고, 사용자 토큰으로 고정 버킷에서 읽는다. 바이트 제한과 내용 파서는 서버에서 적용한다. |
| `supabase/migrations/20261206000700_student_import_staging.sql` | 기존 private 버킷의 임시 접두어에서 덮어쓰기·이동에 필요한 UPDATE를 제한한다. 기존 소유권, 크기, MIME 정책을 사용한다. |
| `pyproject.toml`, `uv.lock`, `vercel.json`, `.vercelignore` | Python 3.12와 ASGI 진입점, 기존 잠금 OR-Tools를 운영 의존성에 포함하고 보호 경로·모델·불필요한 빌드 파일을 제외한다. |
| `tests/test_student_staged_upload.py` | 전용 합성 Supabase·Edge 검증. |

브라우저는 사용자 JWT와 publishable key를 사용한다. FastAPI는 요청의 객체 UUID에 소유자 경로를 붙이고, 실제 바이트를 최대 10 MiB까지 읽어 기존 파서와 중복 방지 RPC에 전달한다. 분석에는 외부 URL, 사용자 입력 경로, 클라이언트 크기·형식 필드를 받지 않는다. 지원 형식 및 확인 절차는 유지한다.

처리 후 서버와 웹에서 임시 파일 삭제를 시도한다. 저장 이전에 서버가 연결 종료를 확인하면 검토본을 만들지 않는다. 취소와 이미 시작된 DB 저장이 겹치면 미확정 검토본이 남을 수 있으며 등록 이력에서 삭제할 수 있다. 토큰 만료나 탭 종료로 삭제가 완료되지 않으면 다음 업로드에서 사용자 소유의 24시간 지난 임시 객체를 정리한다. 돌아오지 않는 계정의 잔류 객체에 대해서는 운영 담당자의 정리 주기를 확정해야 한다. 기존 학적 삭제와 운영자 계정 삭제 절차는 그대로 사용한다.

## 검증

- 전용 로컬 Supabase 마이그레이션 적용 후 집중 Python·Storage·Edge **42건 통과**. 소용량 PDF, 5 MB 초과 PDF, 정확히 10 MiB PNG, 초과 및 미지원 형식, 변조된 PDF, 미인증·타 사용자 거부, 동일 객체 덮어쓰기 방지, 중복 검토본 재사용, 삭제·취소·실패·24시간 지난 임시 파일 정리를 확인했다. B01/B02 파싱, GPA, 졸업요건 관련 합성 회귀도 포함했다.
- 실제 Edge에서 업로드 응답이 Supabase Storage에서 왔고 분석 요청의 JSON 키가 `object_id` 하나뿐인 것을 확인했다. 기존 원시 업로드와 직접 업로드의 작은 PDF 검토 결과도 같았다.
- 오프라인 잠금 확인과 운영 의존성 내보내기를 통과했다. 선택형 학습·개발 패키지를 포함하지 않았고 OR-Tools 버전은 바뀌지 않았다. 이전 Linux Docker의 Python·CP-SAT 증거는 런타임 기준선으로 재사용했다.
- Next.js Webpack 운영 빌드, 운영 HTTPS rewrite 검산, TypeScript, 변경 파일 ESLint와 Ruff를 통과했다. 두 차례 Turbopack 실행의 CSS 처리 자식 프로세스 오류 로그를 보존했다. 최종 실행 증거는 `artifacts/private/final08/`에 있다.

## 운영 재개 조건

사용자는 비공개 GitHub 저장소와 기존 Student Supabase 대상 프로젝트를 정한 뒤, Storage 정책 마이그레이션 및 합성 Preview를 별도로 승인한다. 실제 Preview에서 Node 24, Python 함수 빌드와 크기·메모리·요청 시간, 백엔드 접근 제한, 브라우저 CORS, 10 MiB 업로드, 인증 만료와 잔류 객체 정리를 점검한다. 실제 함수 크기나 계정의 Large Functions 적용 가능성은 미확인이다. `VERCEL_BACKEND_READY`와 `PRIVATE_BETA_READY`는 Preview 검증까지 보류한다.

Hobby 및 기존 Supabase 무료 한도 내 추가 비용 예상은 월 USD 0이다. 실제 사용량과 요금제는 대상 계정에서 확인한다. 이번 실행의 결제·실제 배포·운영 DB 변경·Git push·외부 유료 API·실제 학생 자료 전송은 모두 0건이다. FINAL 07의 P0 `PARTIAL`과 지속 부하 5회 제외 결정, 기존 검토 ZIP 8개는 보존했다. [Vercel 가격](https://vercel.com/pricing) · [Supabase 가격](https://supabase.com/pricing)
