# FINAL 09 FIX 기능 대응

| Stitch | 제품 화면 | 기존 요청 |
| --- | --- | --- |
| `yonsei_ai_planner` | `login` | `POST /session` |
| `ai_1` | `ai-unregistered` | `GET /roadmaps/current?dashboard=true` |
| `ai_2` | `ai-registered` | `GET /roadmaps/current?dashboard=true` |
| `ai_3` | `ai-roadmap-result` | `POST /agent/chat` |
| `01` | `gpa` | `POST /credits/calculate, POST /credits/goal` |
| `02` | `graduation-audit` | `POST /graduation/audit` |
| `03` | `roadmap` | `POST /roadmaps` |
| `04` | `recommendation` | `POST /recommendations/rank` |
| `05` | `timetable` | `POST /timetables/preview` |
| `06` | `registration` | `POST /first-year-strategy/preview, /mileage-strategy` |
| `07` | `saved-plans` | `GET /roadmaps, /timetables, /first-year-strategy, /mileage-strategy` |
| `08` | `academic-records` | `POST /imports/staged, /imports/{id}/confirm` |
| `09` | `settings` | `GET/PUT /planning-preferences` |
| `10` | `signup` | `POST /signup` |
| `11` | `password-reset` | `POST /password/reset, /password/reset/confirm` |
| `12` | `public-catalogue` | `GET /catalogue/*` |
| `13._ai` | `mobile-ai` | `POST /agent/chat` |
| `14` | `mobile-roadmap` | `POST /roadmaps` |
| `15` | `mobile-academic` | `POST /graduation/audit` |

저장 버튼은 응답에 draft가 있을 때만 제공한다. 복합 응답에도 명시 확인을 적용했다. 저장 금지·가정 요청에서 하위 draft를 제거하고, 검증하지 못한 하위 시간표의 저장을 차단했다. 활성화는 기존 로드맵 화면의 별도 명시 확인을 사용한다.
