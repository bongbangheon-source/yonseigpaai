"""Scoped official period and syllabus timing evidence."""

from itertools import groupby

from scripts.import_catalog import meetings

PERIOD_REFERENCE = (
    "https://yiec.yonsei.ac.kr/yiec_en/board/data-useful.do?articleNo=53352&attachNo=57200&mode=download#page=21"
)
EVENING_REFERENCE = (
    "https://urban.yonsei.ac.kr/sswy/board/notice.do?articleNo=100507&attachNo=86738&mode=download#page=1"
)
PERIODS = dict(zip(range(-1, 11), (
    (420, 470), (480, 530), (540, 590), (600, 650), (660, 710), (720, 770),
    (780, 830), (840, 890), (900, 950), (960, 1010), (1020, 1070), (1080, 1130),
), strict=True))
DAYS = "월화수목금토일"

# Exact official archive and version. C05 gives start times without duration.
EXAM_OBSERVATIONS = {
    ("2026-2", "sinchon", "ECO3101", "03", "00", 1): (
        ("midterm", "2026-10-25", 1320, None, "C05 PDF 1쪽"),
        ("final", "2026-11-29", 1320, None, "C05 PDF 1쪽"),
    ),
    ("2026-2", "international", "STA1002", "04", "00", 1): (
        ("midterm", "2026-10-26", 660, 770, "C11 PDF 3쪽"),
        ("final", "2026-12-21", 660, 770, "C11 PDF 3쪽"),
    ),
}


def normalize_meetings(items):
    normalized = []
    for item in items:
        if item.get("status") == "unresolved" and "-1" in item.get("raw", ""):
            parsed = meetings(item["raw"])
            if len(parsed) == 1 and parsed[0].get("day") and -1 in parsed[0]["periods"]:
                normalized.append({**parsed[0], "raw": item["raw"], "source": "reparsed_portal_fragment"})
                continue
        normalized.append(item)
    return normalized


def clock_text(minutes):
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def period_blocks(regular, *, asynchronous=False, evening=False):
    periods_by_number = {**PERIODS, 11: (1140, 1190)} if evening else PERIODS
    blocks = []
    for meeting in regular:
        if not meeting.get("day") or not meeting.get("periods"):
            continue
        def grouping(pair):
            index, period = pair
            return period - index, period in periods_by_number

        for (_, available), consecutive in groupby(enumerate(sorted(set(meeting["periods"]))), key=grouping):
            periods = [period for _, period in consecutive]
            start, end = periods[0], periods[-1]
            known = available and not asynchronous
            blocks.append({"day": meeting["day"], "start_period": start, "end_period": end,
                           "starts_at": clock_text(periods_by_number[start][0]) if known else None,
                           "ends_at": clock_text(periods_by_number[end][1]) if known else None})
    return blocks


def delivery_kind(delivery):
    text = (delivery or "").replace(" ", "")
    if "동영상" in text and ("중복수강불가" in text or "중복불가" in text):
        return "video_restricted"
    if "실시간" in text and ("혼합" in text or "동영상" in text or "대면" in text):
        return "mixed"
    if "동영상" in text:
        return "video_free"
    if "실시간" in text:
        return "live"
    if text in {"대면", "대면수업", "대면강의"}:
        return "campus"
    return "unverified"


def exam_observations(section):
    key = (*(section[name] for name in ("term", "campus", "course_code", "section", "lab")),
           (section.get("syllabus") or {}).get("revision"))
    return [{"kind": kind, "date": day, "start": start, "end": end, "source": source}
            for kind, day, start, end, source in EXAM_OBSERVATIONS.get(key, ())]
