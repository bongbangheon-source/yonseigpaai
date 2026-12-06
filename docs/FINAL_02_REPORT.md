# FINAL-02 신입생 동적 수강신청 전략

**DONE**. 시작 8798013, 로컬 단계 체크포인트 pre-final-02, final-02-dynamic-simulation, final-02-strategy-selection, final-02. PRE의 정상 확인 질문 10/10, 수정 후 상태 손상 0건이며 역사적 상담 완전 성공률 25/100은 그대로다.

36개 조건에서 F0~F11과 동적 분리 실험을 비교했다. 최종 평가 및 독립 seed 각각 조건당 5,000회다. 불가능 16조건은 실제 검산 결과로 분리했다. 운영 기본 F0과 D73을 유지한다. 사용자가 F6~F11을 명시적으로 선택하면 같은 검산 API에서 결과를 받고 저장·재검증할 수 있다.

이번 누적 Luna 지출은 $0.03088475, 직전 이후 추가 $0.00004350, 미정산 $0.00000000다. 전체 상한 $2.00을 유지했다. 실제 신청·운영 DB 변경·배포·원격 push·FINAL-03·FINAL-04-A는 실행하지 않았다. Codex 잔여량은 UNKNOWN이다.

- [PRE 상담 계약](PRE_FINAL_02_REPORT.md)
- [알고리즘 설계](FINAL_02_ALGORITHM_DESIGN.md)
- [시뮬레이션과 사례](FINAL_02_SIMULATION_REPORT.md)
- [전략 분리 비교](FINAL_02_STRATEGY_COMPARISON.md)
- [회귀 및 Edge](FINAL_02_REGRESSION_REPORT.md)
- [공식 데이터 한계](FINAL_02_DATA_LIMITATIONS.md)

재현 명령. 기존 산출물을 덮어쓰지 않도록 새 경로를 지정한다.

~~~powershell
python -m scripts.evaluate_final02 <새-사례-JSON>
python -m scripts.evaluate_final02 <새-사례-JSON> <새-결과-JSON> --repetitions 5000 --seed 73198463
python -m scripts.evaluate_final02 <새-사례-JSON> <새-독립결과-JSON> --repetitions 5000 --seed 901735
~~~

원본과 새 평가 SHA-256은 보호된 artifacts/private/final02/hashes.json에 있다. 종료 커밋은 git rev-parse 'final-02^{}'로 조회한다.
