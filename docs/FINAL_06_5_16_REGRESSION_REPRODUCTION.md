# FINAL 06.5-16 · 회귀·독립 재현

전체 Python·Edge 실행은 874 통과, 6 건너뜀, 0 실패, 0 오류다. 이전 수치는 854/854다. 잠금 환경에 없는 선택 의존성으로 PyTorch 4건, scikit-learn 2건을 건너뛰었다. 최종 학기 전환·선택 수정 뒤에 관련 회귀 66건을 별도로 재실행해 통과했다. 격리 pgTAP는 252/252다. TypeScript·ESLint·프로덕션 빌드와 Ruff를 실행했다.

로컬 Windows의 처음 비어 있던 경로에서 재현 ZIP의 매니페스트를 검증했다. 기존 앱 환경, .env, 데이터 볼륨을 복사하지 않았다. 호스트의 공식 도구 및 다운로드 캐시를 활용했다.

| 계층 | 빈 폴더 |
|---|---|
| LEVEL 1 | PASS |
| LEVEL 2 | PASS |
| LEVEL 3 | PASS |
| LEVEL 4 | PASS |

- verified_manifest · exit 0
- offline_locked · exit 0
- imports_and_cp_sat · exit 0
- old_500 · exit 0
- old_500_independent · exit 0
- new_1000 · exit 0
- v2_independent · exit 0
- real_engine · exit 0 · 66/66
- supabase_fresh_test · exit 0
- supabase_fresh_migrate · exit 0
- supabase_fresh_pgtap · exit 0
- supabase_fresh_dev · exit 0
- supabase_fresh_seed · exit 0
- synthetic_catalogue · exit 0
- real_api_smoke · exit 0 · 18/18

예약 포트 오류를 재현한 후 새 프로젝트의 포트 할당을 수정했다. 수정 이후 기본 실행과 DB 단계는 위 표대로 확인했다. Windows 호스트의 원래 프로젝트에서는 실제 200개 API 평가와 별도 Edge 실행으로 제품 동작을 검증했다. 빈 폴더의 브라우저는 40/40 건이다. 다른 운영체제에서는 실행하지 않았다. [실행 매뉴얼](FINAL_06_5_REPRODUCTION.md)
