# Phase 00 원본 매니페스트

2026-11-30 로컬 검사. [출처 등록부](SOURCE_REGISTER.md)의 Google Drive 기준 목록을 로컬 원본과 그룹·파일명으로 대조했다. Drive의 과거 해시 또는 파일 버전이 제공되지 않아 당시 원본과의 바이너리 동일성은 미확인이다.

| 그룹 | 등록 | 로컬 일치 | 자료 구성 | 주요 사용 Phase |
|---|---:|---:|---|---|
| A | 13 | 13 | CSV 3, PDF 9, XLSX 1 | 04, 09–11 |
| B | 2 | 2 | PDF 2, 사용자 학사정보 | 08–11 |
| C | 11 | 11 | XLSX 1, PDF 10 | 05–07 |
| D | 11 | 11 | PNG 11 | 12–13, 16–21 |
| E | 3 | 3 | PNG 3 | 14, 27–28 |
| F | 5 | 5 | PNG 5 | 15, 27 |
| G | 8 | 8 | PDF 2, PNG 6 | 26–29 |
| H | 3 | 3 | XLSX 3 | 06, 24, 27–28 |
| 합계 | 56 | 56 | 문서·표 31, 이미지 25 | |

- 누락 0, 추가 0, 접근 실패 0, 동일 SHA-256 중복 0. D06·D07·D08·F01 접두어는 등록부에서 여러 파일을 가리킨다. 원본 파일을 식별할 때는 그룹/파일명 전체를 사용한다.
- CSV 데이터 행은 A01 44, A02 18, A03 32개다. XLSX 5개는 총 25시트다. A13 21시트, C01/H01/H02/H03 각 1시트를 읽었다.
- PDF 23개에서 총 4,245페이지를 확인했다. 4,240페이지에서 텍스트를 추출했다. 빈 텍스트 페이지가 있는 4개 파일은 `needs_review`이며 세부 페이지는 [품질 보고서](data_quality_report.md)에 있다.
- PNG 25개에서 헤더·크기·이미지 무결성을 확인했다. 인벤토리의 `image_only`는 PDF/표와 별도 형식 상태다. 로컬 OCR 표본 검토는 [품질 보고서](data_quality_report.md)와 [수집 가능성 검토](collection_feasibility.md)에 범위를 기록했다.

## 로컬 상세 기록

파일별 원본명·상대 경로·바이트 수·SHA-256·확장자·MIME·페이지와 추출 수·시트명과 수·이미지 크기·자료 접근/추출 상태·개인정보 위험·외부 이용 권한·후속 Phase는 `artifacts/private/phase00_inventory.csv`에 기록했다. 이 경로는 프로젝트의 기존 `.gitignore`에 포함된다. 권한 상태 `external_use_unverified`는 원본의 로컬 읽기 결과와 별개다. 내용 검증 수준은 품질 보고서의 근거 위치를 참조한다.

프로젝트 `.env`와 실행 환경에서 `SOURCE_DATA_DIR` 값이 확인되지 않았다. 상위 작업 디렉터리의 `.env`는 없었다. 감사 실행에 `--source ../source_data`를 지정했다. 프로젝트 밖의 해당 A~H 폴더에서 56개 모두 읽을 수 있었다.

## 재현 명령

검증 환경은 Python 3.12.4, PyMuPDF 2.2, openpyxl 3.1.2, Pillow 10.3.0, pytest 7.4.4였다. 의존성이 준비된 Python 환경에서 프로젝트 루트 기준으로 실행한다. 이 패키지들은 Phase 00의 로컬 감사 도구에 사용한다.

```powershell
python -m pytest -q
python scripts/phase00_inventory.py --source ../source_data
python scripts/phase00_inventory.py --source ../source_data --output artifacts/private/phase00_inventory_repeat.csv
(Get-FileHash artifacts/private/phase00_inventory.csv).Hash -eq (Get-FileHash artifacts/private/phase00_inventory_repeat.csv).Hash
```

종료 코드 `0`은 목록과 파싱 검사에서 검토 사유가 없는 경우, `1`은 불일치·중복·접근 실패·추출 검토 항목이 있는 경우, `2`는 구성 또는 실행 오류다. 이번 실제 실행은 PDF 텍스트 검토 항목 4개로 두 번 모두 `1`을 반환했다. CSV 두 개의 SHA-256은 일치했고, Python 표준 라이브러리로 각 원본을 다시 읽어 56개 해시 모두 일치함을 확인했다.
