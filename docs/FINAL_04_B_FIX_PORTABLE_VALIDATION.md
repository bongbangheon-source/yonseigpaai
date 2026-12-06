# 외부 독립 검산

PORTABLE ZIP은 표준 Python 검산기와 실제 솔버 출력, 공개 사실로 만든 규칙 데이터, 패키지 잠금을 포함한다. DB·Docker·OR-Tools 없이 python -I scripts/validate_final04b_fix_portable.py artifacts/private/final04b-fix/portable-input.json 명령을 실행할 수 있다. 실제 대안 167개, GPA·동일과목 2조건, 전체 학사요건 3조건, 시간표와 마일리지 각 2조건, 전수 선수 배치 1건을 통과했다. 전체 60건의 일반 A13 판정은 운영 감사 엔진에서 재계산했고, 별도 표준 검산은 위 수록 범위에 해당한다.

OR-Tools 재생은 공개 카탈로그 파일과 합성 입력을 사용한다. 실제 2024-2-completed 사례 한 건을 DB 없이 다시 실행했고 조건부 전체 충족과 대안 3개를 재현했다. 솔버는 worker 1개와 seed 0, 최적화 호출별 2초 제한을 사용했다. 운영 실험 스크립트는 별도로 로컬 Supabase를 사용한다. 당시에 기록된 종료 상태와 솔버 순서는 평가 산출물에 있다. 모든 목적함수 단계의 bound·gap은 수록되지 않았다.

[validate_final04b_fix_portable.py](../scripts/validate_final04b_fix_portable.py) · [evaluate_final04b_fix.py](../scripts/evaluate_final04b_fix.py) · [replay_final04b_fix.py](../scripts/replay_final04b_fix.py)
