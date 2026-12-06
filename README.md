# 연세대학교 AI 학점계산기 — 개발 문서 패키지

버전 1.0 / 2026-11-30 / 설계 기준선 (구현 전)

## 설치 및 사용

1. VS Code에서 새 프로젝트 폴더(예: `yonsei-ai-planner`)를 생성한다. 기존 저장소가 있다면 먼저 변경 사항을 커밋하고 구조를 확인한다.
2. 이 패키지의 내용물을 저장소 루트에 복사한다. 특히 `AGENTS.md`는 루트에 둔다. `docs/`는 경로를 유지한다.
3. 사용자의 로컬 A~H 자료 폴더는 저장소 밖에 보관한다. 필요한 경우 환경변수 `SOURCE_DATA_DIR`로 그 위치를 지정한다. 파일을 읽을 권한이 있는 환경에서만 사용한다. 원본 개인 학사정보와 인증 정보는 Git/LLM 학습 자료에 넣지 않는다.
4. Codex에서 저장소를 열고 `docs/phases/00.md`의 프롬프트를 그대로 입력한다. 후속 Phase도 파일별로 실행한다. 전체 묶음은 `docs/PHASE_PROMPTS.md`에 있다.
5. 사용자가 지정한 보완 개발 단계 안에서 구현·디버깅·검증을 진행한다. 결과보고서를 남긴 뒤 다음 단계는 사용자 지시에 따라 시작한다. 사용량과 별도 승인 기준은 `AGENTS.md` §6을 따른다.

학사 웹 개발 환경을 시작하려면 [로컬 개발 DB와 앱 실행 절차](docs/development.md#학사-기록과-진단)를 따른다.

## 문서 구성

| 경로 | 역할 |
|---|---|
| `AGENTS.md` | 모든 Codex 작업에 적용되는 불변 기준과 개발 규칙 |
| `docs/PRD.md` | 제품 요구사항, 기능, 알고리즘, 사용자 흐름, 완료 기준 |
| `docs/DATABASE_DESIGN.md` | 논리 DB 설계, 필드·관계·제약·인덱스·RLS·이관 계획 |
| `docs/SOURCE_REGISTER.md` | A~H 56개 자료의 목록 및 이용·검증 상태 |
| `docs/PHASE_PROMPTS.md` | Phase 00~31 전체 프롬프트 및 의존관계 |
| `docs/phases/00.md` ~ `31.md` | 각각 독립적으로 실행할 수 있는 Codex 지시문 |
| `docs/PROGRESS.md` | Phase 진행 기록 (초기에는 모두 미착수) |
| `docs/REMEDIATION_01_REPORT.md` | 보완 개발 01의 실제 검증, 남은 차이와 재개 조건 |
| `docs/REMEDIATION_01_FINAL_REPORT.md` | 전용 개발 DB 연결, 재시작 보존 및 실제 브라우저 검증 |
| `docs/DECISIONS.md` | 설계 결정 및 검증 필요 항목 |
| `.gitignore` | 원본, 비밀값, 학습 산출물 제외 기본안; 기존 파일과 병합 |
| `.env.example` | 실제 키가 포함되지 않은 환경변수 템플릿 |

## 첫 Codex 입력

> `AGENTS.md`, `docs/PRD.md`, `docs/DATABASE_DESIGN.md`, `docs/SOURCE_REGISTER.md`, `docs/DECISIONS.md`, `docs/PROGRESS.md`를 모두 읽어. `docs/phases/00.md`만 수행해. 기존 코드나 자료가 있다면 먼저 확인하고, 실제 검증 결과와 차단 요인을 문서화해. Phase 01로 넘어가지 마.

## 범위와 한계

개발 기준 문서, 실행 프롬프트와 [로컬 개발 환경](docs/development.md)을 제공한다. 원본 56개 파일은 패키지 밖에 보관한다. 규정 검증, 수집 권한 확인과 실제 수집기 실행, AI 학습, 마이그레이션, 배포는 각 Phase의 상태를 참조한다. 기술 버전과 요금, 운영 정책은 적용 시 공식 문서로 확인한다.

## 학업 상담 검증

기본 BASIC과 요청별 동의를 쓰는 GPT-6 Luna 보조 해석을 지원한다. 로컬 계산 도구와 공식 근거를 계속 사용한다. [FINAL-01-FIX 결과](docs/FINAL_01_FIX_REPORT.md) · [설정과 보안](docs/OPENAI_PROVIDER.md)

조건부 계획과 공식 자료의 미확인 범위는 [FINAL-01-FIX-02 실행 보고서](docs/FINAL_01_FIX_02_REPORT.md)를 참고한다.


### 졸업 로드맵 계획 검증

졸업 로드맵은 현재 학적·공식 요건과 사용자 필수 조건을 만족하는 해를 먼저 찾고, 독립 재검산 뒤 대안을 비교합니다. 미래 개설, 분반 시간, 개인 수강 자격이 미확정이면 결과에 확인할 조건을 표시합니다. [로드맵 API](docs/ROADMAP_API.md) · [FINAL 05 PREP FIX 결과](docs/FINAL_05_PREP_FIX_15_FINAL_REPORT.md)


### 대화형 졸업 로드맵

학사 화면에서 첫 계획을 계산하고 저장하세요. 저장 목록에서 활성 계획을 선택하면 자연어 또는 직접 입력으로 개인화 대안을 검산할 수 있습니다. 변경 사항을 비교한 뒤 원하는 버전을 선택할 수 있습니다. 로컬 DB를 기존 환경에서 갱신하는 절차와 서비스 계약은 연결 문서에 있습니다. [로컬 개발](docs/development.md) · [로드맵 API](docs/ROADMAP_API.md)

## 로드맵 검산 및 개인화

로컬 백엔드의 기존 Supabase 서비스 권한으로만 검산한 로드맵을 저장·선택한다. 기존 `serve-api`는 전용 로컬 스택에서 필요한 자격증명을 읽는다. 독립 API 환경에서는 `STUDENT_ROADMAP_SERVICE_KEY`를 백엔드 비밀 저장소에만 설정한다. 기존 저장 계획은 이력에서 확인하고 최신 근거로 재계산해 새 버전을 저장할 수 있다.

[API와 조건 변경](docs/ROADMAP_API.md) · [FINAL 05 FIX 결과](docs/FINAL_05_FIX_15_FINAL_REPORT.md)

## 통합 학사 상담

인증한 학생은 학사관리의 상담 화면에서 GPA·졸업 진단, 공식 규정, 시간표와 수강신청 전략을 이어서 조회할 수 있습니다. 활성 로드맵은 사용자 선택으로만 변경됩니다. 기본 모드는 외부 모델 없이 동작하는 BASIC입니다. [FINAL 06 결과](docs/FINAL_06_19_FINAL_REPORT.md)

## FINAL 06.5 FIX 로컬 검증

BASIC의 공통 자연어 분석과 검토 패키지는 [FINAL 06.5 FIX 결과](docs/FINAL_06_5_FIX_17_FINAL_REPORT.md)에 있다. FINAL 07 진입은 NOT_READY다.
