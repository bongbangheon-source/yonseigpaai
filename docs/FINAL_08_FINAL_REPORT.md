# FINAL 08 · Vercel 배포 준비 결과

**`VERCEL_BACKEND_BLOCKED` · `USER_ACTION_REQUIRED`**. 현재 10 MiB 학적 업로드 계약은 Vercel Hobby FastAPI의 기본 4.5 MB 요청 한도를 넘는다. Large Functions 베타는 최대 5 GB의 함수 패키지에 적용된다. 20 MiB 요청 본문 베타는 Fluid Compute와 Pro 또는 Enterprise의 Performance 4 GB가 필요하다. 기존 업로드를 유지하는 Vercel Pro 후보는 비용 승인과 실제 Preview 검증을 기다린다. [Vercel Functions 제한](https://vercel.com/docs/functions/limitations) · [Large Functions 발표](https://vercel.com/changelog/vercel-functions-can-now-be-up-to-5-gb-in-package-size)

## 기준과 판정

| 범위 | 상태 |
| --- | --- |
| 00 제품 기준 | 로컬 HEAD `cd0ce96`, 검증 제품 `f0d0f38`, 패키지 기준 `48ee650`. 앱 트리 `fba3082506f711937ca02752522ef965b591fe3e`와 두 잠금 파일 일치. Git 원격 0개. |
| 01 런타임 | Linux Docker 통과. Vercel Hobby의 현재 업로드 경로 BLOCKED. 실제 Vercel 빌드·워밍·부하 미실행. |
| 02 백엔드 | 비용 승인 후 Pro FastAPI 우선 검토. 분리 Docker는 대체 후보. |
| 03 프론트엔드 | 운영 HTTPS 환경값 검증과 rewrite 계약을 실제 실행했다. 새 플랫폼 빌드는 미실행. |
| 04 운영 Student Supabase | 로컬 Student 연결과 클라우드 설정을 구분했다. 운영 Student 대상, 실제 데이터 존재 여부, 원격 마이그레이션 적용 상태는 미확인이다. |
| 05 보안 | 로컬 Git 이력·작업 트리 검사 및 FINAL 07의 소유권·계정 삭제 근거 재사용. 외부 Preview 접근 제한과 운영 요청 제한은 미검증. |
| 06 제품 및 Preview | `LOCAL_PRODUCT_VERIFIED`, `PREVIEW_DEPLOYMENT_NOT_RUN`, `PRIVATE_BETA_READY` 미충족. |
| 07–08 문서 및 상태 | 직접 배포 가이드와 상태 파일을 작성했다. `DEPLOYMENT_CONFIGURATION_READY` 미충족, `PUBLIC_RELEASE_NOT_RUN`. |

## 이번 실행과 재사용한 증거

- 기존 Linux x86-64 Docker 이미지에서 현재 ASGI 코드와 잠금 파일을 읽기 전용으로 사용했다. 네트워크 차단, 1 vCPU·2 GiB 환경의 Python 3.12.16에서 잠금 버전 불일치 0개, 개발·학습 패키지 검출 0개, CP-SAT `OPTIMAL` 목표값 10, PDF·Pillow 기본 로딩, Uvicorn 시작·종료를 확인했다. `/health`는 200, Student DB 미설정 `/ready`는 503이었다. 시작 후 health까지 6.475초, 서버 최대 RSS 약 230 MiB였다. 제품 트래픽의 메모리·응답시간이나 Vercel 패키지 크기로 환산하지 않았다.
- Linux 설치 라이브러리는 약 405 MiB였다. 배포 함수에는 앱과 Vercel 패키징 파일이 추가되므로 Python 일반 500 MB 상한 통과는 실제 함수 빌드로 확인해야 한다. 선택형 임베딩 가중치는 470,641,600바이트다. BASIC은 공식 Supabase 근거의 기존 어휘 검색을 사용하며 Torch·Transformers와 모델 원본은 운영 후보에 포함하지 않는다. 벡터 모드의 로딩 RSS는 이번에 측정하지 않았다. [Vercel Python 런타임](https://vercel.com/docs/functions/runtimes/python)
- 학적 본문은 요청에서 읽어 메모리에서 처리한다. 서버리스의 디스크 지속성에 의존하지 않는다. 공식 자료 조회는 Supabase Data API를 사용하며 DB DSN이 필요 없다. 로드맵 최대 동시 솔버 2개와 대기열은 프로세스 단위라 배포 전체의 한도는 별도 검증 대상이다.
- Next.js 설정 실행으로 운영 값 누락 시 루프백 기본값 거부, HTTPS 운영 rewrite, 로컬 기본 rewrite를 확인했다. 앞선 명령의 PowerShell 인용 오류는 stdin 방식으로 수정했다. Linux 첫 검증의 라우터 객체 판별 오류는 실제 HTTP 요청으로 교체했다. 제품 파일 수정은 없었다.
- 로컬 Git은 이력 blob 1,803개, 이력 경로 843개, 작업 트리 842개를 검사했다. 구성된 비밀값과 일치하는 문자열, 지정된 비밀키 패턴, 보호 경로 후보는 검출되지 않았다. 학번 형태 후보는 두 테스트 파일의 합성 가림 처리 사례로 확인했다. 원격 이력은 존재를 확인하지 못했다. 패턴 검사의 한계는 그대로 남는다.
- FINAL 07의 잠금·앱 트리 일치를 확인하고 필수 회귀 945건, 실제 API 200/200, Edge 40/40, 사용자 여정 60/60, 모바일 24/24, 권한 30/30, 별도 합성 계정 삭제와 pgTAP 252/252 및 프로덕션 빌드 증거를 재사용했다. B01 대조 미확인과 미래 개설 불확실성은 유지한다. [FINAL 07 보고서](FINAL_07_FINAL_REPORT.md)

## 종료와 재개

FINAL 07의 P0 `PARTIAL`은 보존했다. 남은 지속 부하 5회는 사용자 결정으로 향후 개발 범위에서 제외했다. 완료 10회와 중단·보류 기록은 그대로 유지했다. 실제 배포, 결제, 원격 push, 운영 DB 변경, 보호 자료 전송 및 외부 유료 API 호출은 모두 0건이다.

재개하려면 **Vercel Pro Preview 검증의 비용 한도** 또는 **무료 업로드 경로 변경 범위**를 먼저 결정한다. 그 후 실제 Student Supabase 대상과 비공개 저장소를 확인한다. 공개 운영 전 개인정보처리방침·보존 정책, 운영 RLS·Storage·요청 제한, 배포 권한이 있는 공식 자료와 실제 학생 검증 범위를 확정해야 한다. 실행 및 롤백 경로는 [배포 가이드](FINAL_08_VERCEL_DEPLOYMENT_GUIDE.md)에 있다.
