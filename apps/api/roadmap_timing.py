"""Validate observed class time while keeping future and unknown times conditional."""

from collections import defaultdict

from apps.api.catalogue_routes import section_details
from apps.api.yonsei_timing import DAYS


def observed_schedule(section):
    details = section_details(section)
    if details["schedule_state"] == "online_video":
        return (), True
    intervals = defaultdict(list)
    for block in details["meeting_blocks"]:
        if block["starts_at"] is None:
            continue
        start, end = (int(value[:2]) * 60 + int(value[3:5])
                      for value in (block["starts_at"], block["ends_at"]))
        if start < end:
            intervals[DAYS.index(block["day"])].append((start, end))
    merged = []
    for day, blocks in intervals.items():
        for start, end in sorted(blocks):
            if merged and merged[-1][0] == day and start < merged[-1][2]:
                merged[-1] = (day, merged[-1][1], max(end, merged[-1][2]))
            else:
                merged.append((day, start, end))
    return tuple(sorted(merged)), details["schedule_state"] == "observed"


def constrain_observed_times(model, variables, candidates):
    periods = defaultdict(list)
    for option in candidates:
        if not any(blocks for _, blocks, _ in option.section_schedules):
            continue
        picks = []
        for section_id, blocks, _ in option.section_schedules:
            pick = model.new_bool_var(f"schedule:{option.course.id}:{section_id}")
            picks.append(pick)
            for day, start, end in blocks:
                periods[option.course.term, day].append(model.new_optional_fixed_size_interval_var(
                    start, end - start, pick, f"{section_id}:{day}:{start}"))
        model.add(sum(picks) == variables[option.course.id])
    for group in periods.values():
        if len(group) > 1:
            model.add_no_overlap(group)


def independent_schedule(options):
    by_term = defaultdict(list)
    for option in options:
        if option.section_schedules:
            by_term[option.course.term].append((option.course.id, option.section_schedules))
    witness = {}
    attempts = 0

    def choose(groups, index, occupied):
        nonlocal attempts
        if index == len(groups):
            return True
        key, schedules = groups[index]
        for section_id, blocks, known in sorted(schedules, key=lambda row: (not row[2], row[0])):
            attempts += 1
            if attempts > 10000:
                return False
            if any(day == other and max(start, begins) < min(end, finishes)
                   for day, start, end in blocks for other, begins, finishes in occupied):
                continue
            if choose(groups, index + 1, (*occupied, *blocks)):
                witness[key] = {"section_id": section_id, "timing_verified": known}
                return True
        return False

    for groups in by_term.values():
        if not choose(sorted(groups, key=lambda row: len(row[1])), 0, ()):
            return False, {"status": "SEARCH_INCOMPLETE" if attempts > 10000 else "CONFLICT", "sections": {}}
    known = len(witness) == len(options) and all(row["timing_verified"] for row in witness.values())
    return True, {"status": "VERIFIED" if known else "CONDITIONAL", "sections": witness}
