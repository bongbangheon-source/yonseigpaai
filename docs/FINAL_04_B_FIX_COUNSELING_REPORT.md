# 복합 BASIC 학업 상담

합성 계정의 로컬 인증 API에서 로드맵, 시간표, 둘의 복합 요청, 재학생 마일리지, 공식 미래 분반 부족을 평가했다. 5개 유형 각 10건, 총 50/50건이 통과했다. 복합 요청은 현재 시간표의 공강과 졸업 로드맵의 여러 학기를 분리한다. 명시된 후속 휴학 학기는 대화 계획에 넣는다. 공유 스냅샷의 Decimal 직렬화와 마일리지 분반 매핑 오류를 수정했다. 개별 요청의 합성 문장·도구 실행·상태는 평가 ZIP에 포함된다.

외부 생성형 모델은 새로 호출하지 않았다. 기존 Luna 의도 해석 계약과 검증 가능한 계산 도구의 연결을 유지했다. [integrated_agent.py](../apps/api/integrated_agent.py) · [planning_outcome.py](../apps/api/planning_outcome.py) · [evaluate_final04b_fix_counseling.py](../scripts/evaluate_final04b_fix_counseling.py)
