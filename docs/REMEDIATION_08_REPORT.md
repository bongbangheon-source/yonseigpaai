# REMEDIATION 08 — 강의평 다중 라벨 분류 모델

2026-12-03 · **PARTIAL**. 시작 체크포인트 `250c6f3` (`remediation-07`). 합성 학습과 로컬 추론까지 실행했다. 실제 I 후기의 학습·독립 평가·대량 추론은 **BLOCKED**다. D58에는 이러한 용도의 이용 근거가 없고 독립 검수한 정답도 없다.

## A–H. 기준선, 재사용, 출처와 권리

| 항목 | 확인 결과 |
| --- | --- |
| I 로컬 자료 | `reviews.jsonl`, `sentences.jsonl`, `training_labels.jsonl`, `course_coverage.json`, `audit_summary.json`, `reprocess.py`, `README.md`의 해시 7/7 일치. 후기 18,406건, 문장 71,068개, 과목 코드 582개, 분반 포함 코드 743개. 경제학 후기 2,603건, 문장 9,736개, 과목 32개. 기존 분반 내 후보 대표 17,226개·문장 66,828개. 분반 간 후보까지 고려한 기존 보수 대표 16,058개. |
| 기존 레거시 | 03-DATA의 다섯 주제 각 200개를 유지했다. 고유 위치 716개, 복수 후보 116개, 위치 미확인 168개다. 재전처리 문장 정확 일치 602개다. 수강 정보는 2011-2~2024년 여름이고 2024-2 이후 0건이다. 숫자는 기존 감사 결과와 해시로 연결했다. 라벨별 신규 판정이나 재전처리는 실행하지 않았다. |
| 전용 로컬 개발 DB | 공식 590분반 가운데 폐강 15, 강의계획서 10, 기존 비공개 지표 150행. 승인된 서비스 후기 점수 0행, 보관 후기 원문 0행. 신규 학습 행·모델 지표 DB 적재는 0행. |
| 기존 구현 재사용 | Phase 17 위치·분할 및 중복 메타데이터 계약, Phase 18 코사인 후보 샘플러, Phase 19 진단 루틴, Phase 20 점수 함수, 07 실자료 감사 기준선을 재사용했다. 원본은 읽기 전용 해시·메타데이터 확인에 사용했다. |
| 환경 | Windows, 기존 `.venv/dev`의 Python 3.12.4, 논리 CPU 8개, RAM 16,873,869,312바이트. CPU PyTorch 2.9.1+cpu, Transformers 4.57.3, scikit-learn 1.7.2. CUDA 학습과 VRAM 할당 0. 모델 캐시에 학습 후보의 사전학습 가중치를 확인하지 못했다. [환경과 실행 명령](development.md#후기-분류-로컬-학습) |

YBIGTA에서 공개 소스를 직접 확인했다. KSS로 후기를 분리하고 `jhgan/ko-sroberta-multitask`으로 문장을 임베딩한다. 별도 주제 탐색에 LDA 5개를 사용한다. 후보 선별 구현은 Flag 임베딩과의 **Manhattan 거리**를 사용한다. 문서와 함수에 토픽당 최대 1,000개·전체 5,000개 목표가 있으며, I의 레거시 1,000개와 같은 데이터셋이라는 근거는 없다. 이번 구현의 후보 선별에는 기존 코사인 샘플러와 로컬 문자 TF-IDF를 사용했다. [YBIGTA 전처리](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer/tree/main/ds/topic_classification/preprocess) · [LDA 코드](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer/blob/main/ds/topic_modeling/main.py) · [후보 선택 구현](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer/blob/main/ds/topic_classification/labeling_for_train_dataset/select_dataset.py)

YBIGTA KoBERT 코드는 텍스트를 고정 길이로 토큰화하고 단일 클래스를 softmax와 argmax로 선택한다. 학습 코드는 seed 1234, 검증 20%, 배치 32, 학습률 2e-5, 3 epoch, `eval_f1` 최적 체크포인트를 사용한다. 후기·중복 연결 그룹을 걸쳐 분할하지 않는 보장은 해당 분할 코드에서 확인되지 않았다. 백엔드는 강의코드·주제로 묶고 Chroma의 문장·주제 컬렉션에서 조회한다. LLM 자동 라벨링과 실제 레거시 1,000개의 생성 이력은 읽은 소스만으로 재현하지 못했다. 다중 라벨 구현은 독립 작성했다. [KoBERT 학습 코드](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer/blob/main/ds/topic_classification/kobert/train.py) · [데이터셋](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer/blob/main/ds/topic_classification/kobert/dataset.py) · [Chroma 적재](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer/blob/main/be/load_data/Chroma_load_data.py) · [벡터 조회](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer/blob/main/be/VectorRepository.py)

공개 트리에서 YBIGTA 소스·리뷰 재사용을 승인하는 라이선스 파일을 확인하지 못했다. KoBERT와 KLUE-RoBERTa의 공식 모델 출처를 식별했다. SKTBrain KoBERT 저장소에는 Apache-2.0, KLUE 프로젝트 저장소에는 CC BY-SA 4.0이 표시된다. 이 확인 범위는 각 저장소의 라이선스다. 두 공개 배포본 모두 model.safetensors를 제공하며 카드에 개별 license 필드는 비어 있다. KoBERT는 XLNetTokenizer, KLUE-RoBERTa는 BertTokenizer 설정을 제공한다. 체크포인트별 재배포 조건과 전체 로컬 로딩은 미검증이다. 실측 가중치는 임의 초기화한 로컬 합성 산출물이다. [YBIGTA 트리](https://github.com/YBIGTA/25th-project-EverytimeAnalyzer) · [KoBERT 저장소](https://github.com/SKTBrain/KoBERT#license) · [KLUE 저장소](https://github.com/KLUE-benchmark/KLUE#license) · [KoBERT 모델 카드](https://huggingface.co/skt/kobert-base-v1) · [KLUE-RoBERTa 모델 카드](https://huggingface.co/klue/roberta-base)

## I–Q. 라벨 계약, 후보와 분할

- `multilabel-v1`의 6개 상위 주제는 내용·부담·교수 및 스타일·시험·학점·기타다. 하위 주제별 다중 선택과 방향, 팀플·과제의 유무, 과제량·난이도·체감 부담, 시험 유형·난이도·부담, 학점 관대함과 평가 방식에 별도의 출력을 둔다. 개인 성적을 관대함 정답으로 쓰지 않는다.
- 원문 위치와 명시적 부재를 보존한다. 미언급·불명·검수 전 라벨의 손실은 마스킹한다. 수치 근거는 후기 작성자의 주장 상태와 원문 위치를 갖는다. 모델이 가진 근거 위치는 입력 유지 구간이다. 좁은 근거 구간의 자동 학습과 다양한 수치 표현 검수는 이어서 검증할 수 있다. [라벨링 가이드](REVIEW_LABELING.md)
- 합성 90후기·360문장으로 후보 32개를 골랐다. Flag 코사인, 기존 후보 알고리즘의 대표·희소·경계·난수 선택을 사용한다. 한 연결 그룹에서 한 후보와 동일 후기의 근접 문맥을 내보낸다. 검수 도구는 보호된 JSON 목록과 일관성 검증 스키마다. 실제 후보 생성, 신규 사람 검수 및 학습 승인 라벨은 각 0건이다. 합성에서 다루지 않은 하위 주제 Flag와 검수자 간 일치도는 미검증이다.
- 기본 연결 그룹 분할 252/52/56문장(63/13/14후기). 시간 184/88/88, 과목 240/60/60문장이다. 동일 후기와 정규화 문장 지문, 중복 후보 연결을 전이적으로 묶는다. 시간·과목 경계를 가로지르는 그룹은 제외한다. 해당 제외 규칙은 별도 회귀 입력에서 확인했다. 홀드아웃 성능은 합성 문장 패턴이 공유되는 환경에서 측정했다.

## R–AA. 학습, 평가 및 모델 선택

| CPU 실행 | 주제 micro F1 | 주제 macro F1 | 학습 구간 초 | 프로세스 최고 RAM MiB | 모델 KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| TF-IDF 문자 2–5그램 그룹 분할 | 0.993 | 0.982 | 9.9 | 155 | 256 |
| TF-IDF 시간 홀드아웃 | 0.911 | 0.871 | 11.0 | 155 | 201 |
| TF-IDF 과목 홀드아웃 | 0.986 | 0.952 | 12.8 | 155 | 252 |
| BERT 소형 합성 | 0.579 | 0.770 | 67.0 | 394 | 102 |
| RoBERTa 소형 합성 | 0.603 | 0.770 | 54.2 | 394 | 102 |

- 위 수치는 합성 전용 로컬 실행이다. 실제 데이터 학습 0건, 실제 독립 테스트 성능 N/A, 실제 운영 모델 선택 BLOCKED다. 소형 Transformer는 1층, 은닉 24, 최대 96토큰, AdamW, 배치 16, 최대 8 epoch, seed 42다. 가중 BCE·CE를 속성 마스크에 적용하고 검증 손실을 기준으로 조기 종료할 수 있다. 선형은 주제와 속성별 OvR을 적용했다.
- 검증셋에서 임계값을 선택한다. 팀플·과제 부재는 검증 정밀도 최소 0.90과 별도 표본 기준을 적용한다. 확률 보정 진단과 실제 재보정은 구분한다. 현재 ECE, Brier, abstain, 지표별 혼동행렬을 산출하며 실제 데이터 기준 보정은 미검증이다.
- 핵심 지표별 합성 평가와 오류는 로컬 평가 JSON에 기록했다. 같은 지표라도 검증셋 최소 지지수를 충족하지 못하면 비워 둔다. 과제 수량, 어려움, 체감 부담과 팀플 부재를 독립 판정한다.

## AB–AM. 추론, 저장, 회귀 및 판정

- 학습 산출물은 토크나이저, 모델 설정, 헤드·라벨·검증 임계값 및 모델/자료/분할 해시와 패키지 버전을 저장한다. 모든 실행에서 재로딩 전후 비교 오차는 0이었다. 모델 로딩 0.067~0.152초, 단건 4.3~12.9ms, 32문장 배치 약 1,200~2,335문장/초를 관측했다. 병렬 테스트 중 측정한 로컬 샘플이며 71,068문장 실제 처리 시간은 N/A다.
- 합성 스트리밍 추론의 저장 및 재개를 검증했다. 실제 대량 추론 0문장. 집계는 연결 그룹·지표당 한 표본, 부재와 저부담 및 충돌을 분리한다. Phase 07의 공식 관측과 로컬 `MODEL_ESTIMATED` 미리보기를 구분한다. 학생 API의 점수, 40/30/20/10 가중치, 학사 제약 및 후기 권한 계약을 유지했다.
- RAG는 과목 코드, 학기, 보호된 후기·문장 참조, 근거 유지 위치, 모델/자료 버전, 권리와 검수 상태를 받는다. 확인된 공식 과목·교수·분반 ID가 없는 항목은 미확인으로 유지한다. 09의 계약·합성 개발은 가능하다. 실제 원문 임베딩, 인덱싱·재제공은 목적별 권리와 매칭 근거 확인이 필요하다.
- DB 접근 통제는 기존 로컬 pgTAP 134건에서 검증했다. 새 SQL 마이그레이션이 없다. 학습·검수·추론 파일과 대형 가중치는 Git 제외 로컬 경로에 보관한다. 원격 서비스·배포·유료 학습을 사용하지 않았다.
- 문제를 확인하고 로컬 scikit-learn 설치를 복구했다. NumPy 어휘 인덱스를 JSON 정수로 직렬화하고, 미언급 지표의 빈 관측 행과 모순된 부재 집계를 수정했다. 토크나이저가 넣은 CLS 위치로 풀링하고 단일 입력에 XLNet 전용 문장 구분 ID를 전달하지 않도록 고쳤다. 서명 대신 버전과 파일 해시로 로컬 무결성을 검증하며, 이용 근거 문서는 별도로 확인한다.

| 완료 항목 | 상태 |
| --- | --- |
| 공개 선행 구현 분석 | PARTIAL · 공개 코드 확인, LLM 라벨 생성 이력 미확인 |
| 기존 구현 재사용, 재전처리 계약·해시 대조, 레거시 상태 보존 | DONE · 7개 해시 일치, 기존 1,000개 검수 이력 유지 |
| 신규 분류 체계, 가이드, 검수 도구 | DONE · 로컬 JSON과 검증 스키마 |
| Flag 및 후보 선별 | PARTIAL · 합성 32개, 실자료 후보와 미대표 하위 주제 검증 미실행 |
| 그룹 분할, 시간순 검증, 과목 홀드아웃 | DONE · 합성 데이터로 분할과 실행 검증 |
| TF-IDF·KoBERT 계열·KLUE-RoBERTa 계열 구현 | DONE · 선형 및 작은 비사전학습 Transformer로 실행 |
| 실제 자료 학습, 독립 평가, 운영 모델 선택·대량 추론 | BLOCKED · 이용 권리 및 독립 검수 라벨 미확보 |
| 보정 진단과 임계값 | PARTIAL · 합성 진단 실행, 실제 검증 데이터 미확보 |
| 후기 집계·07 추천 연결 | DONE · 내부 미리보기. 실제 서비스 지표 승격 BLOCKED |
| 모델 저장·재로딩, 자료 접근 통제 | DONE · 로컬 무결성 검증 및 권한 회귀 |
| 09 데이터 계약 | DONE · 합성 인터페이스 준비 완료. 실자료 인덱싱과 서비스는 이후 승인 범위에 따름 |

### 변경 파일

- 분류 코드 `ml/review_training_data.py`, `ml/review_synthetic.py`, `ml/review_candidates.py`, `ml/review_linear.py`, `ml/review_transformer.py`, `ml/review_metrics.py`, `ml/review_inference.py`
- 실행·검증 `scripts/review_classifier.py`, `scripts/verify_review_classification.py`, `tests/test_review_classifier.py`
- 문서 `DECISIONS.md`, `PROGRESS.md`, `DATABASE_DESIGN.md`, `SOURCE_REGISTER.md`, `development.md`, Phase 17~19, `REVIEW_LABELING.md`, 본 보고서

실자료를 재개할 때는 학습·평가·추론·공개 각 목적의 권한 근거와 매칭된 해시, 학습 및 독립 평가용 검수 라벨, 검증된 사전학습 가중치와 토크나이저를 확인한다. 로컬 체크포인트는 `remediation-08`이다.

### 추가 합성 실측

- fixture 360문장 구성 0.435초, 후보 32개 생성 1.244초. 혼합 실행과 캐시 상태에 따라 변동한다. 토크나이저 별도 실행은 BERT 0.069초, RoBERTa 0.090초였다(각 360문장). 측정 시 디스크 여유 약 295.1GB, Torch의 CUDA 장치 수 0이었다.
- 그룹 검증 ECE는 선형 0.107, BERT 0.056, RoBERTa 0.069다. 표본이 적어 실제 보정 비교는 할 수 없다. 선형 테스트의 팀플 부재 재현율은 2/2, 과제 부재 2/3이다. 시간 홀드아웃에서 관대함 `NORMAL`의 재현율은 1/5였다. 수치는 해당 헤드의 합성 평가다.
- 추론 360문장을 신규 저장했고 같은 문장 360개를 재실행에서 재사용했다. 후기·지표 집계 157개 가운데 로컬 추정 가능 114, 미확인 43이다. 실제 추론과 DB 적재는 각 0건이다.

### 테스트 범위

- 후기 관련 28건은 기존 전처리·라벨링·추천과 신규 학습·분할·추론을 함께 실행했다. 신규 회귀는 원문 위치, 마스크, 레거시의 복수·미확인 연결, 샘플링, 누출 방지, 모델 저장, 변조 거부, 중복 재처리, 추천 점수 상태를 다룬다.
- 실제 자료의 라벨 정답, 반어·이중부정 일반화, 속성별 외부 성능, 공식 교수·분반 매칭, CPU 실자료 전체 처리량은 미검증이다. 표본을 추가로 검수할 때는 명시적 팀플·과제 부재 및 존재, 학점 관대함 경계 사례를 우선한다.
- 신규 Python 변경의 Ruff, ESLint, TypeScript 확인을 통과했다. 저장소 전체 Ruff는 기존 Phase 00 인벤토리 스크립트와 테스트에서 9개 스타일 진단을 반환했다.
- Python·Edge 전체 200건 중 199건이 통과했다. 기존 학사 PDF 화면 테스트 1건은 전체 실행에서 5초 대기 제한을 넘겼다. 격리 재실행은 동일 기준으로 통과했고 PDF 업로드 HTTP 200 및 응답 3.196초를 관측했다. 별도 파서 실측은 최초 3.465초, 후속 0.780초와 0.541초였다. 전체 스위트 한 번의 실행 결과와 격리 재검증은 구분한다. 최종 토크나이저 수정은 후기 관련 테스트 28건과 소형 Transformer 두 학습 실행에서 재검증했다. 기존 학사 화면과 PDF 파서 코드는 이전과 동일하다.
