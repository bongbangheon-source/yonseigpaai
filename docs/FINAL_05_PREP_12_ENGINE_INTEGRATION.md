# 엔진 통합

공개 첨부의 학기·캠퍼스·분반·실습·교과목 코드·제목·학점과 원본 해시를 보존한다. 검증 표시가 있는 교양 분류만 RPC에서 반환한다. 소유자 이력에는 공식 적용 학기와 제목이 맞을 때 정규 분류를 적용한다. 후보를 생성해 대상 학기의 개설 근거, 실제 등록 자격, 목표 가능 상태를 따로 남긴다. 솔버는 원래 조건을 보존하고 선택 후 A13 감사 및 제약 재검증을 실행한다.

[academic_context.py](../apps/api/academic_context.py) · [roadmap_inputs.py](../apps/api/roadmap_inputs.py) · [personal_roadmap.py](../apps/api/personal_roadmap.py) · [test_final05_prep.py](../tests/test_final05_prep.py)
