# 실제 API 및 브라우저 연결

기존 Edge 흐름에서 로그인, 합성 기록 업로드, 졸업 진단, 로드맵 생성, 시간표의 계획 연동, 계획 저장, 학사 조건 수정, 재검증과 소유권 격리를 실행했다. 같은 계정에 공식 코드 변경 재수강이 전달되는지는 별도 실제 로컬 인증 API로 검증했다. 별도 로컬 인증 API에서 같은 합성 계정으로 GPA·졸업 진단, 로드맵, 저장, 연결 시간표, 마일리지 상담, 학적 변경, 변경 감지, 재검증, 재계산의 9개 작업을 실행했다. 휴학 변경 후 저장 계획은 재계산 필요를 반환했다. 전 사용자 흐름과 마일리지까지 한 개의 연속 Edge DOM 실행으로 연결하는 검증은 남아 있다.

[test_roadmap_browser.py](../tests/test_roadmap_browser.py) · [test_final04b_edge.py](../tests/test_final04b_edge.py) · [test_academic_chat_browser.py](../tests/test_academic_chat_browser.py) · [roadmap-panel.tsx](../apps/web/app/study/roadmap-panel.tsx) · [verify_final04b_fix_runtime.py](../scripts/verify_final04b_fix_runtime.py)
