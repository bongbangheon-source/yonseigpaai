"""Dated Seoul/International first-year registration evidence."""

GUIDANCE = "https://uc.yonsei.ac.kr/uc/guidance/register.do"
ADVISING = ("https://creyon.yonsei.ac.kr/uc/notice/student-notice.do?"
            "articleNo=12458&attachNo=12746&mode=download#page=46")
NOTICES = {
    "2026-1": ("2026-02-24", "2026-03-05", "2026-03-09", "942492", "12459", "G02"),
    "2026-2": ("2026-08-25", "2026-09-03", "2026-09-07", "943624", "15053", "G01"),
}
RECOMMENDED = {"2026-1": frozenset({"ECO1103", "STA1002"}),
               "2026-2": frozenset({"ECO1101", "ECO1104", "STA2105"})}


def registration_policy(term, progression_year, entry):
    result = {"term": term, "progression_year": progression_year, "entry": entry,
              "status": "POLICY_UNVERIFIED", "stages": [], "source_url": None}
    if term not in NOTICES:
        return result
    date, change_start, change_end, notice, expansion, ref = NOTICES[term]
    source = f"https://www.yonsei.ac.kr/bbs/sc/58/{notice}/artclView.do"
    result.update(source_url=source, version=f"{ref}-freshman-v1", guidance_url=GUIDANCE, advising_url=ADVISING)
    if progression_year > 1 or entry in {"transfer", "other"}:
        return {**result, "status": "SEPARATE_REGISTRATION_REQUIRED"}
    if progression_year != 1:
        return {**result, "status": "PROGRESSION_UNVERIFIED"}
    result.update(status="VERIFIED_WINDOW", stages=[
        {"id": "freshman_window", "starts_at": f"{date}T09:00:00+09:00", "ends_at": f"{date}T17:00:00+09:00",
         "method": "first_come_waitlist", "waitlist_reset": True},
        {"id": "adjustment", "starts_at": f"{change_start}T08:00:00+09:00", "ends_at": f"{change_end}T17:00:00+09:00",
         "method": "first_come_waitlist", "waitlist_reset": True},
    ], adjustment_notice={
        "scope": "uc_foundation_science_and_uc_liberal_arts", "stage": "adjustment",
        "confirmed_section_increases": None,
        "source_url": f"https://creyon.yonsei.ac.kr/uc/notice/student-notice.do?articleNo={expansion}&mode=view",
    })
    if entry == "first_entry" and term == "2026-1":
        result["designated_and_automatic"] = [
            {"course": "YONSEI RC101", "operation": "manual_designated_section"},
            {"course": "RC자기주도활동1", "operation": "automatic_after_adjustment"},
        ]
    return result
