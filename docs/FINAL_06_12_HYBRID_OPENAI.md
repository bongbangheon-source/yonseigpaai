# FINAL 06-12 · HYBRID_OPENAI

## 승인 범위와 비용

D81·D82의 BASIC 기본, 선택형 HYBRID_OPENAI, GPT-6 Luna 단일 계약을 적용했다. 공개 Responses API에서 gpt-6-luna 모델 식별자를 확인했다. 실제 프로젝트 권한·호출 가능 범위·실측 품질과 비용은 미검증이다. [Responses API 모델 계약](https://developers.openai.com/api/reference/resources/responses/methods/retrieve) · [프로젝트 모델 조회 계약](https://developers.openai.com/api/reference/resources/models/methods/list)

- 요청별 명시 동의, 승인 계정과 실행 설정, 허용 모델, 비용 상한 및 원장 예약을 적용한다.
- 허용한 학사 추상 신호만 외부 투영한다. 원문 학적, 포탈 수치, 인용 자료, 세션과 비밀은 투영에 포함하지 않는다.
- 로컬 의도 후보만 수락한다. 명시적 로드맵 연동 또는 불명확한 조건은 외부 후보 선택 대상에서 제외한다.
- 제한 시간·오류·스키마 거부와 정산 여부를 구분한다. 외부 승인 부재 또는 오류에서 BASIC으로 복귀한다.

실제 외부 요청과 과금 0회. 모의 결과는 로컬 검증과 안전한 폴백 범위다.

[기존 모델 계약](OPENAI_PROVIDER.md) · [비용](AI_COST_CONTROL.md) · [Provider 테스트](../tests/test_openai_hybrid.py)
