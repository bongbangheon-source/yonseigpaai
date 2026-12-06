"""Historical public registration windows and allocation policy."""

from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
PRIORITY_BASIS = "https://economics.yonsei.ac.kr/economics/community/under_notice.do?articleNo=474879&mode=view"
REGULAR_BASIS = "https://yonsei.ac.kr/bbs/sc/58/943624/artclView.do"
PRIORITY_LIMIT = 5
PRIORITY_MILEAGE_PER_CREDIT = 4
PRIORITY_GRADE_QUOTA_LIMIT = 80

WINDOWS = {
    "general_mileage": ((8, 10, 9), (8, 11, 17)),
    "freshman_separate": ((8, 25, 9), (8, 25, 17)),
    "registration_change": ((9, 3, 8), (9, 7, 17)),
    "additional": ((8, 13, 9), (8, 14, 17)),
}


def registration_window(row, phase, at, year, facts):
    if at is None or at.tzinfo is None or row.get("term") != "2026-2" or row.get("campus") != "sinchon":
        return "UNKNOWN"
    if phase == "econ_priority":
        if row.get("department") != "ECON":
            return "UNKNOWN"
        day = 30 if facts.get("over_term") is True or year == 4 else 31 if year == 3 else None
        window = ((7, day, 10), (7, day, 15)) if day else None
    else:
        window = WINDOWS.get(phase)
        # Late return approvals have their own published opening time.
        if phase == "general_mileage" and facts.get("return_status") == "returning":
            approval = facts.get("return_approved_on")
            if facts.get("return_approved") is not True or not approval or not "2026-07-13" <= approval <= "2026-08-10":
                return "UNKNOWN"
            if approval == "2026-08-10":
                window = ((8, 11, 9), (8, 11, 17))
    if not window:
        return "UNKNOWN"
    opening, closing = (datetime(2026, month, day, hour, tzinfo=KST) for month, day, hour in window)
    return "BEFORE" if at < opening else "CLOSED" if at >= closing else "OPEN"


def priority_plan(requested_courses, allocated, budget):
    """Calculate a retrospective plan from confirmed allocations supplied by the caller."""
    requested = set(requested_courses)
    if budget < 0 or len(requested) != len(requested_courses) or len(requested) > PRIORITY_LIMIT:
        raise ValueError("invalid_priority_plan")
    if set(allocated) - requested or any(type(value) is not int or value <= 0 for value in allocated.values()):
        raise ValueError("invalid_priority_allocation")
    charged = PRIORITY_MILEAGE_PER_CREDIT * sum(allocated.values())
    if charged > budget:
        raise ValueError("priority_charge_exceeds_budget")
    return {"mileage_charged": charged, "remaining_budget": budget - charged,
            "held_courses": sorted(allocated), "max_requests": PRIORITY_LIMIT,
            "grade_quota_ceiling_percent": PRIORITY_GRADE_QUOTA_LIMIT, "source": PRIORITY_BASIS}
