# 공식 필드 의미

| 공식 공개 클라이언트 필드 | 확인 의미 | 운영 적용 |
|---|---|---|
| `hy` | 학년 열 | 대상학년 표시. 허용·권장·제한의 관계는 미확인 |
| `atnlcPercpCnt`, `cnt` | 정원, 참여 인원 | 공식 신청 집계. 물리좌석과 실제 배정 인원을 따로 다룸 |
| `mjrprPercpCnt` | 2전공 포함 전공자 정원 열 | 과거의 전공 신청자 수 해석보다 공식 열 이름 적용 |
| `sy1PercpCnt`~`sy6PercpCnt` | 학년별 1~6 표시 | 정원 표의 하위 표시. 개인별 배정이나 자격 정보로 사용하지 않음 |
| `excstPosblYn` | 요약 화면의 교환학생 가능 여부 표시 | 분반별 미보관 값과 공식 적용 조건은 미확인 |
| `usePosblMaxMlgVal` | Max Mileage 표시 | 신청 점수 상한 |
| `minMlg`, `maxMlg`, `avgMlg` | 신청 최저·최고·평균 | 실제 선발 하한 미확인 |
| `atntnMattrDesc`, `medcHyLisup`, `timtbDplctPermKindCd`, `chngPosblYn`, `cgprfNndsYn` | 보관 클라이언트 스키마에서 이름 확인 | 실제 값·공식 의미 미확인 |

근거는 보관 `mileage-client.js` 열 바인딩, G07~G11의 익명 집계 표시, [REMEDIATION 11 검증](REMEDIATION_11_REPORT.md)이다. 0은 명시값, null은 미확인 또는 억제다. 잔여석 표의 현인원은 UIC First 이후 게시 시점 기준으로 보존한다.
