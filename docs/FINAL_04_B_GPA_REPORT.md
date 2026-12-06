# FINAL-04-B · GPA와 목표 평점

Decimal로 취득학점, 평점 가중치, 평점 합계와 학기·누적 평점을 분리한다. 학습 기록이 모호하면 목표 GPA는 UNVERIFIED_RECORDS를 반환한다. 아직 확정되지 않은 예측 성적의 경고는 이미 확인된 현재 평점의 계산을 막지 않는다. 가중치가 양수인 추가 학점에서 필요한 평균을 계산해 표시 단위에서 올림한다. 평점 미산입 과목·인정학점은 이 분모를 늘리지 않는다.

실제 B02와는 학기별 GPA 5/5, 누적 지표 3/3이 일치했다. 독립 정수 평점 계산과 신규 Fraction 평가를 별도로 실행했다. 신규 가중치 152건, 제외 설정 10건, 학점 인정 분리 20건에 F, P/F, 철회, 진행, 소수 및 0학점이 포함된다. 전공 GPA에는 모든 학생에게 적용할 공식 별도 책임 규칙을 추가하지 않았다. [공식 연세대 성적 기준](https://www.yonsei.ac.kr/sc/277/subview.do)

[credit_engine.py](../apps/api/credit_engine.py) · [academic_routes.py](../apps/api/academic_routes.py) · [test_final04b_academics.py](../tests/test_final04b_academics.py)
