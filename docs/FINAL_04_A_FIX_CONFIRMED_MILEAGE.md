# 확정 자격과 마일리지 최대값

`apps/api/mileage_joint.py`의 `JointProblem.confirmed_usage`는 일반 마일리지 확정 자격이 있는 입찰 후보만 남기고 확보 과목 고정을 유지한다. 기존 하드 제약 최대값을 계산하는 모델 복제 경로를 재사용한다. 조건부 D73 최대값과 확정 자격의 하드 제약 최대값은 별도로 반환한다. 최적값을 증명하지 못한 경우 상태 및 상·하한을 제공한다.

`apps/api/mileage_strategy.py` 및 `apps/api/mileage_strategy_routes.py`의 미리보기와 검증 응답에서 확인한다. 전체 확정·일부 확정·미확인만 있음·과목 수 제약 위반을 각각 합성 후보로 검산했다.
