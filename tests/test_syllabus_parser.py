import json

from scripts.parse_syllabus import extract_fields, latest_revision


def test_syllabus_conditions_and_privacy():
    lines = [
        (1, 60, "2026학년도2학기수업계획서"),
        (1, 100, "최초수정일 2026-08-20 08:00:00"),
        (1, 120, "교과목명 합성 학정번호-분반번호SYN1234-01"),
        (1, 174, "수업시간 화1 강의실 동영상(중복수강불가)"),
        (1, 219, "평가유형 절대평가"),
        (1, 360, "연락처 synth-private@example.invalid"),
        (1, 410, "이전 ECON 3230 과목과 중복되어 수강할 수 없습니다. 학번은 확인합니다."),
        (1, 460, "1. 한국어 회귀분석을 이해한다."),
        (1, 780, "1/4 SyntheticPrintOwner2026-11-30 12:00:01"),
        (2, 390, "중간시험 기말시험 퀴즈 개인과제 팀과제 출석 기타"),
        (2, 420, "20% 30% 20% 20% 0% 10% 0%"),
        (2, 480, "Group Project 기말시험 전에 제출"),
        (2, 530, "선수추천과목 금융공학의이해(1) 온라인강의사이트 LearnUs"),
        (3, 120, "선수과목으로 미시경제원론이 요구됩니다."),
        (3, 150, "학과 내규에 따라 상대평가함"),
        (3, 260, "출석(20점) + 온라인개인과제40점(8회X 5점) + 퀴즈40점 + 중간40점 + 기말60점 = 200점 만점"),
        (3, 300, "1주 2026-09-01 2026-09-07 Course opening"),
    ]
    parsed = extract_fields(lines)
    assert parsed["teamwork_presence"] is True
    assert set(parsed["flags"]) == {"grading_type_conflict", "teamwork_table_text_conflict"}
    assert [item["value"]["kind"] for item in parsed["prerequisites"]] == ["recommended", "required"]
    assert parsed["restrictions"][1]["value"] == {
        "kind": "prior_course_exclusion", "course_code": "ECON 3230",
    }
    assert parsed["weekly_plan"][0]["value"]["week"] == 1
    exported = json.dumps(parsed, ensure_ascii=False)
    assert "SyntheticPrintOwner" not in exported and "synth-private" not in exported


def test_invalid_table_sum_and_revision_tie_are_visible():
    parsed = extract_fields([
        (2, 390, "중간시험 기말시험 퀴즈 개인과제 팀과제 출석 기타"),
        (2, 420, "20% 20% 20% 20% 0% 10% 0%"),
    ])
    assert "assessment_sum" in parsed["flags"]
    assert parsed["teamwork_presence"] is None
    old = {"modified": {"value": "2026-06-15 09:00:00"}, "source_sha256": "old"}
    new = {"modified": {"value": "2026-07-15 09:00:00"}, "source_sha256": "new"}
    assert latest_revision([new, old]) is new
    assert latest_revision([new, {**new, "source_sha256": "other"}]) is None
