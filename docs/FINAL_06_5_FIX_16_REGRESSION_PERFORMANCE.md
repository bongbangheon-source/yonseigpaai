# FINAL 06.5 FIX 16 · 회귀 및 계산 성능

최종 Python·Edge 회귀 883 통과, 6 건너뜀, 4 실패. 격리 Supabase pgTAP 252건이 통과했다. 전체 Edge 포함 실행에서 이전 브라우저 네 경로의 실패를 기록했다. 세 경로는 로컬 서비스 준비 검사, 한 경로는 재로그인 후 활성 계획 로딩 확인이었다. 같은 최종 코드로 실패 목록을 분리 실행한 결과는 4/4건 통과다. Ruff, TypeScript, ESLint와 Next 프로덕션 빌드를 검증했다. 최종 ZIP 재현은 패키지 외부 sidecar를 참조한다.

합성 로드맵은 신규 66/66과 이전 66건 실행을 함께 검증했다. 이전 고정 표본과 현재 조건 변형의 상세 분모 및 독립 검산은 평가 ZIP의 `roadmaps-132.json`에 있다. 전체 졸업 충족 조건, 기존 유효 계획 보존, 불필요 추가 해 탐색 여부를 독립 검산했다. 기존 B01 미확인 자료의 공식 확인 상태를 변경하지 않았다.

동일 Windows 잠금 환경과 같은 카탈로그 SHA, 학적, 시드를 사용한 순차 측정이다. A는 FINAL 06, B는 FINAL 06.5, C는 FIX다. 실행 당시 다른 로컬 프로세스 부하가 엄격히 고정되지는 않았다. 기존 보고의 1.04/1.15초와 4.05/4.68초는 별도 환경의 기록이다. 실험은 보호 학적 내부 계산이며 자연어 전 단계와 HTTP 부하의 동일 조건 비교는 별도 측정이 필요하다. FIX TestClient p50 438.8ms, p95 1173.4ms, 최대 2435.7ms이다. 실제 브라우저에서 수집한 유한한 HTTP 표본은 `performance-summary.json`에 담았다.

- A / legacy 완전해 20/20, 지연 `{"first_valid_ms":{"samples":20,"p50":3289.45,"p95":4042.5},"total_ms":{"samples":20,"p50":3295.45,"p95":4047.1},"first_complete_ms":{"samples":20,"p50":3289.45,"p95":4042.5},"preserved_complete_after_optional_timeout":0,"max_ms":5028.4}`
- A / current 완전해 20/20, 지연 `{"first_valid_ms":{"samples":20,"p50":4147.15,"p95":4440.3},"total_ms":{"samples":20,"p50":4155.049999999999,"p95":4449.4},"first_complete_ms":{"samples":20,"p50":4147.15,"p95":4440.3},"preserved_complete_after_optional_timeout":0,"max_ms":4972.9}`
- B / legacy 완전해 20/20, 지연 `{"first_valid_ms":{"samples":20,"p50":3520.0,"p95":3877.7},"total_ms":{"samples":20,"p50":3525.55,"p95":3884.1},"first_complete_ms":{"samples":20,"p50":3520.0,"p95":3877.7},"preserved_complete_after_optional_timeout":0,"max_ms":5597.8}`
- B / current 완전해 20/20, 지연 `{"first_valid_ms":{"samples":20,"p50":4395.95,"p95":5373.2},"total_ms":{"samples":20,"p50":4403.35,"p95":5381.7},"first_complete_ms":{"samples":20,"p50":4395.95,"p95":5373.2},"preserved_complete_after_optional_timeout":0,"max_ms":5502.4}`
- C / legacy 완전해 20/20, 지연 `{"first_valid_ms":{"samples":20,"p50":3490.75,"p95":3794.5},"total_ms":{"samples":20,"p50":3498.4,"p95":3800.1},"first_complete_ms":{"samples":20,"p50":3490.75,"p95":3794.5},"preserved_complete_after_optional_timeout":0,"max_ms":4839.0}`
- C / current 완전해 20/20, 지연 `{"first_valid_ms":{"samples":20,"p50":4211.799999999999,"p95":4622.5},"total_ms":{"samples":20,"p50":4218.9,"p95":4627.1},"first_complete_ms":{"samples":20,"p50":4211.799999999999,"p95":4622.5},"preserved_complete_after_optional_timeout":0,"max_ms":4686.9}`

건너뛴 선택 의존성은 BASIC 진입 필수 기능이 아니다. scikit-learn 2건은 강의평 후보와 선형 학습, torch 4건은 KoBERT·KLUE-RoBERTa 분류기, 토크나이저 풀링, 학습 재개를 검증한다. 실험 모델 가중치는 ZIP에서 제외했다. 실제 테스트 ID는 `performance-summary.json`에 기록한다.
