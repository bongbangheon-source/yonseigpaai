# FINAL-04-B · A13 검수

2026-07-10 경제학부 공개 첨부와 로컬 A13의 SHA-256이 일치했다. 개발 DB에 같은 해시의 번들 1개가 있고 코드용 번들은 재생성 결과와 구조·값이 같다. 최신 적용 시트 선정은 10개 개정 계열에서 이뤄지고 일반입학/일반편입을 분리한 구현 경로는 11개다. 원본 시트 수, 개정 계열, 적용 경로, 학번별 묶음을 각각 센다. [공식 게시물](https://bce.yonsei.ac.kr/economics/community/under_notice.do?articleNo=444578&mode=view)

원본 SHA-256은 3fcc7bdad5d10326376de8a880cddc68ad531224ecddc6a263d3475d5cae4ec3이다.

| 시트 번호 | 비어 있지 않은 행 | 시트 지문 앞 12자리 |
|---:|---:|---|
| 1 | 66 | 3a087fc4307e |
| 2 | 36 | 700ad076027c |
| 3 | 37 | 6136cb2d9b99 |
| 4 | 45 | 2187c132af61 |
| 5 | 30 | b96f94195ac7 |
| 6 | 36 | c7613b27dfeb |
| 7 | 33 | ebbcf3af44fc |
| 8 | 33 | af655a4324a4 |
| 9 | 19 | a0743ec6dc78 |
| 10 | 20 | a2241590bf30 |
| 11 | 19 | 454aef1f4cdb |
| 12 | 19 | 9f8c3ae16a4c |
| 13 | 19 | 163d7cf7f29c |
| 14 | 20 | 28d2ca07a814 |
| 15 | 17 | 773551d6e148 |
| 16 | 19 | cfd40a06c21c |
| 17 | 12 | e1814577e5ed |
| 18 | 14 | 5383e5bf530d |
| 19 | 21 | 14d54f49f2a6 |
| 20 | 15 | 0341d8ec46b8 |
| 21 | 37 | dff238ea7926 |

| 적용 경로 | 학번 | 적용 시트 | 원본 임계값 |
|---|---|---:|---|
| regular_single | 2023–2024 | 2 | total 126, liberal 34, advanced 45, major 48, major_electives 33 |
| general_transfer | 2023–2024 | 2 | total 126, liberal 34, advanced 45, major 48, major_electives 33 |
| economics_primary_double | 2023–2024 | 6 | total 126, liberal 34, advanced 45, major 36, major_electives 21 |
| economics_secondary_double | 2023–2024 | 11 | major 36, major_electives 21 |
| degree_transfer | 2023–2024 | 14 | total 58, major 51, major_electives 36, advanced 30, liberal 4 |
| expected_graduate_double | 2023–2024 | 15 | major 48, major_electives 33, advanced 30 |
| regular_single | 2025–2026 | 2 | total 126, liberal 34, advanced 45, major 48, major_electives 24 |
| general_transfer | 2025–2026 | 2 | total 126, liberal 34, advanced 45, major 48, major_electives 24 |
| economics_primary_double | 2025–2026 | 6 | total 126, liberal 34, advanced 45, major 36, major_electives 12 |
| economics_secondary_double | 2025–2026 | 11 | major 36, major_electives 12 |
| degree_transfer | 2025–2026 | 14 | total 58, major 51, major_electives 27, advanced 30, liberal 4 |
| expected_graduate_double | 2025–2026 | 15 | major 48, major_electives 24, advanced 30 |
| global_basic_education | 2023–2023 | 5 | total 126, major 48, major_electives 33, advanced 45, liberal 24 |
| global_basic_education | 2024–2024 | 5 | total 126, major 48, major_electives 33, advanced 45, liberal 27 |
| global_basic_education | 2025–2025 | 5 | total 126, major 48, major_electives 24, advanced 45, liberal 27 |
| commerce_undecided | 2025–2026 | 4 | major 36, major_electives 12, total 126, advanced 45, liberal 34 |
| minor | 2023–2025 | 18 | major 24, major_electives 9 |
| advanced_major | 2023–2026 | 19 | major 60, major_electives 33 |
| micro_major | 2023–2026 | 20 | 별도 과목군 |

부전공 원본의 소계 24는 원문 관측이다. D39가 적용한 최저 총점은 21이며 기초 6, 필수 6, 선택 9를 함께 평가한다. 원본 임계값은 기반 번들에 남긴다. 원본보다 넓은 모든 입학연도와 학생 유형에 확대 적용하지 않는다. [적용표](graduation_rule_matrix.md)

검수 코드는 [audit_final04b_sources.py](../scripts/audit_final04b_sources.py), [adopt_a13.py](../scripts/adopt_a13.py), [a13_adopted.py](../apps/api/a13_adopted.py)다. 시트 지문과 번들 일치는 정규화 재현성이다. 조건부 인정 문구의 학교 개별 판단까지 입증하지 않는다.
