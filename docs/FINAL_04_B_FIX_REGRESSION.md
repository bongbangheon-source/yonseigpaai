# 최종 회귀

| 검증 | 결과 |
|---|---|
| Python·실제 Edge 전체 | 791/791 · 291.84초 |
| 격리 로컬 DB pgTAP | 18개 파일 · 219/219 |
| 동일과목 업로드 및 A13 | 합성 소유자의 재수강 취득·평점·졸업 합계 일치 |
| 통합 인증 API | 9단계 |
| 복합 BASIC 상담 | 50/50 · 신규 외부 호출 0 |
| Python·Node 보안 감사 | Python 44개 및 Node 잠금 감사, 알려진 취약점 0건 |
| 정적 검사·잠금 | Ruff, ESLint, uv lock 검사, npm ci dry-run 통과 |
| Next.js 운영 빌드와 브라우저 | Edge 흐름 안에서 시험한 운영 빌드 통과 |
| Docker | 네트워크 없이 health HTTP 200 · UID 65532 |
| 합성 DB 백업·복구 | 프로필과 계획, 소유자/다른 계정 RLS 복구 확인 |

초기 회귀는 기본 임시 디렉터리 권한 오류로 19건이 실행되지 않았다. 저장소 안의 pytest 임시 경로에서 재실행했다. 상담의 Decimal 직렬화와 마일리지 분반 사전 처리 오류를 재현해 수정했다. 기존 호출 인터페이스의 옵션을 유지하고 최종 전체 회귀를 다시 실행했다.

[test_final04b_fix.py](../tests/test_final04b_fix.py) · [test_final04b_edge.py](../tests/test_final04b_edge.py) · [verify_remediation16_restore.py](../scripts/verify_remediation16_restore.py)
