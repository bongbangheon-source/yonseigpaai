# FINAL-04-B · 전체 회귀

| 실행 | 결과 |
|---|---|
| Python·실제 Edge 통합 회귀 | 785/785 · 361.87초 |
| 신규 Edge 내부 인증 API | 22개 흐름 |
| 기존 실제 화면 | 로그인, 업로드, 졸업 진단, 시간표 연결, 저장 및 소유권 검증 포함 |
| 격리 Supabase 마이그레이션·pgTAP | 17파일 · 209/209 |
| 합성 DB 백업 및 별도 복구 | 프로필·설정 및 계획 각 1건, owner/peer RLS 검증 |
| Ruff, ESLint, TypeScript, production build | 통과 |
| uv 및 npm 잠금 | 검증 완료. npm은 최종 잠금으로 별도 설치 |
| Python 보안 감사 | 44개 확인 · 알려진 취약점 0건 |
| npm audit | 개발 의존성 minimatch 11.0.9의 낮음 1건을 11.0.10으로 수정 · 재감사 0건 |
| Docker 빌드 및 실제 기동 | 네트워크 차단 상태 health HTTP 200 · UID 65532 |

로드맵 초기 미리보기와 시간표 연동에서 입력 학적 범위가 달라 409가 났다. 동일 소유자 스냅샷으로 계산하도록 수정했다. 이후 전체 테스트에서 합성 PDF 업로드 응답보다 DOM 탐색이 먼저 만료됐다. 해당 POST의 HTTP 성공을 먼저 검증하며, 같은 UI 표시는 계속 필수로 검사한다. FINAL-04-B에서 추가한 22개는 인증 브라우저 API 흐름이다. 신규 DOM 화면 흐름만 20개를 새로 입증하지는 못했다.

[test_study_browser.py](../tests/test_study_browser.py) · [test_roadmap_browser.py](../tests/test_roadmap_browser.py) · [test_final04b_edge.py](../tests/test_final04b_edge.py) · [verify_remediation16_restore.py](../scripts/verify_remediation16_restore.py)
