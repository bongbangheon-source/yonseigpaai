# FINAL 06-13 · 상담 화면

## 상담 화면

현재 활성 조건을 조회하고 미채택 대안과 구분해 표시한다. 학기별 GPA 표, B01·B02 대조 요약, 추천 근거, 분반, 전략과 출처를 구조화해 보여 준다. 기록된 실제 도구 순서와 검증 상태를 펼쳐볼 수 있다.

상담 처리 중 취소, 실패한 입력 재요청과 검산한 로드맵의 확인 후 저장을 연결했다. 활성 선택과 복원은 기존 로드맵 화면을 사용한다. 실제 검증 범위는 Edge와 로컬 API 기록에 따른다.

[상담 화면](../apps/web/app/study/page.tsx) · [응답 표시](../apps/web/app/study/academic-chat-reply.tsx) · [Edge](../tests/test_academic_chat_browser.py)
