# 운영 연결

| 진입점 | 계산 경로 | 확인 범위 |
|---|---|---|
| 성적 업로드 및 GPA | 소유자 임포트 → 확인 RPC → 재수강 관계 → GPA | 합성 기록의 실제 로컬 API |
| 졸업 진단 및 목표 GPA | 소유자 스냅샷 → 영역 근거·동일과목 → A13 | 확정 학점과 계획 가정 구분 |
| 개인별 로드맵 | 스냅샷·카탈로그 → 자격 → CP-SAT → 학기별 재계산 | 조건부 충족·부분·불가능·근거 부족 |
| 저장 및 시간표 | 로드맵 입력 버전 → 저장 → 재검증 및 시간표 | 현재 공식 분반만 실제 분반 선택에 사용 |
| BASIC 상담 | 공통 프로필 → 졸업 진단·로드맵·시간표·전략 | 합성 소유자, 기존 Luna 계약 |

[academic_routes.py](../apps/api/academic_routes.py) · [personal_roadmap_routes.py](../apps/api/personal_roadmap_routes.py) · [personal_timetable.py](../apps/api/personal_timetable.py)
