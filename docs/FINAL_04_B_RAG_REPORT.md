# FINAL-04-B · 공식 RAG

공식 개발 인덱스에 신규 질문 100개로 검색했다. 긍정 80개와 학기 밖 계획서 음성 20개다. 384차원 로컬 임베딩을 사용했다. 실행 시간은 임베딩을 제외한 RAG RPC 시간이다.

| 방식 | 상위 10건의 근거 | MRR | Recall@3 | 음성 조회 | p95 |
|---|---:|---:|---:|---:|---:|
| lexical | 78/80 | 0.942 | 97.5% | 20/20 | 25.38 ms |
| vector | 75/80 | 0.806 | 83.8% | 20/20 | 29.63 ms |
| hybrid | 78/80 | 0.876 | 93.8% | 20/20 | 20.61 ms |

두 일반편입 교양 질문의 기존 기대 키는 세 방식 모두에서 반환되지 않았다. A13의 일반편입 산입 모형은 교양 적용 범위를 transfer_liberal_credit 확인 필요로 보존한다. 벡터 방식에서는 이중전공·상경계열 전공 총계 근거 3건도 상위 10건에서 누락됐다. 최초 평가의 분모를 유지했다.

[evaluate_final04b_counseling.py](../scripts/evaluate_final04b_counseling.py) · [evaluate_official_knowledge.py](../scripts/evaluate_official_knowledge.py) · [academic_knowledge.py](../apps/api/academic_knowledge.py)
