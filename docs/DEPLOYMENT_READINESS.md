# Phase 17 요청 범위의 배포 사전 준비

2026-12-04 KST. 기존 번호별 Phase 17은 강의평 전처리 단계다. 이 문서는 자율 연속 개발 요청에서 별도로 지정한 배포 준비를 다룬다. 프로젝트의 Phase 명세와 실제 후기 권한을 유지한다.

## 운영 구조

Vercel의 `apps/web` 빌드에서 동일 출처의 `/api/v1`을 별도 HTTPS FastAPI 백엔드로 전달한다. API는 전용 Supabase 운영 프로젝트의 Data API와 개인 세션, RLS를 사용한다. BASIC이 기본 상담 경로다. FINAL-01의 외부 모델 선택은 OpenAI의 명시적 동의 및 원장 정책을 따르며, 기존 로컬 모델 실험은 이력으로 보존한다. [Vercel 모노레포](https://vercel.com/docs/monorepos/monorepo-faq) · [OpenAI 설정](OPENAI_PROVIDER.md)

| 값 | 운영 설정 위치 |
| --- | --- |
| `APP_ENV=production`, `STUDENT_API_ORIGIN` | Vercel 빌드 환경. 대상은 선택한 백엔드의 경로 없는 HTTPS 주소 |
| `STUDENT_SUPABASE_URL`, `STUDENT_SUPABASE_PUBLISHABLE_KEY` | Python API의 서버 환경. 운영 프로젝트의 HTTPS API와 publishable key |
| `LLM_MODE=BASIC`, `ENABLE_EXTERNAL_AI_PROCESSING=false` | Python API. BASIC에 외부 LLM 키가 필요 없다 |
| 서비스 역할과 마이그레이션 연결 권한 | 운영자 비밀 저장소. 웹 빌드와 학생 API 프로세스에서 분리 |
| Auth URL·리디렉션·메일 | 승인된 운영 및 별도 미리보기 프로젝트 설정 |

Next 빌드는 운영 모드에서 로컬 기본 주소와 부적절한 API 주소를 거부한다. 프론트는 동일 출처로 요청한다. API는 외부 브라우저 출처에 인증된 CORS 접근을 열지 않는다. 운영 ingress에서 HTTPS, 요청 본문 크기, IP 요청량, 계산 동시성 및 타임아웃을 적용한다. 학생 RLS는 전달 계층과 독립적으로 검증한다. 컨테이너는 잠근 Python 의존성과 계획 그룹을 설치하고 비특권 사용자로 실행한다. `/health`는 프로세스, `/ready`는 공개 DB 조회와 솔버 준비를 구분한다. graceful shutdown 한도는 25초다. [컨테이너 정의](../Dockerfile)

## 후보와 비용

| 후보 | 확인한 운영 특성 | 결정에 필요한 실측 |
| --- | --- | --- |
| Render 무료 Web Service | 15분 미사용 후 정지, 보통 약 1분 재가동, 로컬 파일시스템 임시 | 시험 환경의 콜드 스타트와 정해진 CPU·RAM에서의 CP-SAT 검증. [공식 제한](https://render.com/docs/free) |
| Render 고정 인스턴스 | 인스턴스별 CPU·RAM과 기본 비용이 달라짐 | 사용량과 최저 메모리 요구량으로 상품 선택. [공식 가격](https://render.com/pricing) |
| Cloud Run | CPU·메모리·요청량·리전·청구 방식에 따라 산정 | 동시성, 인스턴스 상·하한, 콜드 스타트, 연결 수와 지역 지연 측정. [공식 가격](https://cloud.google.com/run/pricing) |
| Vercel 및 Supabase Cloud | 프론트와 운영 DB·Auth·Storage 별도 산정 | 프로젝트 성격에 맞는 플랜, 전송량, Storage, 지역과 백업 조건 확인. [Vercel 가격](https://vercel.com/pricing) · [Supabase 가격](https://supabase.com/pricing) |

월 예상 요청은 활성 학생 수 × 학생당 요청 수로 산정한다. BASIC 월 비용은 프론트 기본·초과량, 백엔드 CPU·RAM·요청량, DB·Storage, 네트워크·백업·로그·도메인 비용을 합산한다. 선택형 Provider 비용은 승인된 호출 비율 × 월 요청 × 실제 호출당 입력·출력 토큰 단가를 추가한다. 승인된 가격표와 운영 요청량으로 값을 입력한다. 무료 용량과 단가는 계약 전에 다시 확인한다. 가입·리소스 생성·결제는 실행하지 않았다.

## DB 전환 및 복구

1. 별도 스테이징 프로젝트에서 마이그레이션을 순서대로 적용하고 pgvector, RLS, Auth와 Storage 소유권을 확인한다. 학교 공식 공통 데이터만 승인된 이관 목록으로 구성해 건수·해시·중복을 검증한다.
2. 운영 변경 전에 복구 시점과 책임자를 정한다. DB 백업과 Storage 객체·설정의 복원 절차를 따로 검증한다. 앱과 DB 변경은 이전 API와의 호환성을 확인하고, 실제 운영 전환과 롤백은 별도 승인 후 진행한다. [Supabase 백업](https://supabase.com/docs/guides/platform/backups)
3. 합성 계정으로 다른 사용자 데이터·계획·파일의 접근 제한을 다시 확인한다. 백업과 운영 로그에서 성적, 인증값, 세션 쿠키, 보호 후기 및 개인 신청 원본을 제외하거나 지정한 보호 저장소에만 관리한다.

## 운영 검증 게이트

| 항목 | 상태 |
| --- | --- |
| 프론트 빌드, API 시작·종료, 로컬 회귀 및 격리 복원 | 로컬 검증 완료. 최종 API 이미지의 Pillow 13.0.0과 비특권 실행 확인 |
| 실제 백엔드·Vercel·Supabase 운영 프로젝트, 상한·인증·비밀값 정리 | 사용자 결정 및 운영 설정 필요 |
| 종단 TLS와 URL, ingress 제한, 실운영 Health/Readiness, 복구 시간 | 실제 환경 검증 필요 |
| 개인정보 정책과 운영 RLS, 실부하, 외부 LLM 승인 및 비용 상한 | 배포 전 검증 |

가용성, p50·p95·p99, 상태코드별 오류율, DB 연결·풀 대기, CPU, 메모리, 디스크, 솔버 종료 상태, 자료 갱신 시각을 운영 지표로 수집한다. 외부 Provider를 나중에 승인한 경우 별도 공유 원장으로 호출·토큰·비용 상한을 확인한다. 접근 거부 및 계산 실패는 범주와 건수로 기록한다.

외부 통신을 차단한 최종 컨테이너에서 실제 HTTP `/health` 200과 미설정 `/ready` 503을 확인했다. 1 CPU·512MiB 제한에서 유휴 메모리 59.99MiB를 관측했다. 전용 로컬 DB가 연결된 API는 양쪽 모두 200이었다. 기존 공식 RAG의 벡터 검색은 로컬 E5로 검증했다. 배포 이미지는 모델 파일을 포함하지 않으므로 운영 벡터 기능에는 검증한 가중치와 별도 메모리 측정이 필요하다. 어휘 검색은 BASIC에서 계속 사용한다.

FINAL-01-FIX의 운영 모델 설정은 GPT-6 Luna만 허용한다. API는 기본 BASIC으로 동작한다. 운영 원장 정책, 보호 정보 외부 처리, 운영 DB와 실제 트래픽 검증은 출시 전 단계로 남아 있다. [상태와 재개](FINAL_01_FIX_REPORT.md)
