"""Compare the three H sources and classify all adopted local sections."""

import json
import re
from collections import Counter, defaultdict
from time import perf_counter
from unittest.mock import patch

import psutil

from apps.api.capacity import room_capacity, section_capacity
from apps.api.capacity_routes import capacity_records, course_capacity
from apps.api.student_store import StudentStore
from scripts.integrate_yonsei_catalogue import local_evidence
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, status
from scripts.phase00_inventory import source_root
from scripts.verify_review_recommendations import sql


def verify():
    start = perf_counter()
    _, sources = local_evidence(source_root(None, ROOT / ".env"))
    parsed = perf_counter() - start
    persisted = sql("""select r.locator, r.room, r.kind, r.seats, r.lower_seats, r.upper_seats, s.checksum
                       from private.room_capacity_observations r join private.data_sources s on s.id=r.source_id""")
    by_locator = {row["locator"]: row for row in persisted}
    rooms = defaultdict(list)
    source_counts = {}
    for source in sources:
        ref = source["ref"]
        source_counts[ref] = len(source["rows"])
        for row in source["rows"]:
            old = by_locator[row["source"]]
            assert old["checksum"] == source["sha256"] and old["room"] == row["room"]
            assert [old[field] for field in ("kind", "seats", "lower_seats", "upper_seats")] == [
                row[field] for field in ("kind", "value", "lower", "upper")]
            campus = "international" if ref == "H02" else "sinchon"
            rooms[campus, old["room"]].append(old)
    assert sum(source_counts.values()) == len(persisted) == 499
    course_codes = sql("select course_code from public.courses where catalog_namespace='YONSEI' and validation_status='verified'")
    local = status(DEV_DIR, DEV_ID)
    start = perf_counter()
    elapsed = []
    with patch.dict("os.environ", {"STUDENT_SUPABASE_URL": local["API_URL"],
                                   "STUDENT_SUPABASE_PUBLISHABLE_KEY": local["PUBLISHABLE_KEY"]}):
        store = StudentStore()
        rows = []
        for code in course_codes:
            clock = perf_counter()
            rows.extend(capacity_records(store, code=code["course_code"])["items"])
            elapsed.append((perf_counter() - clock) * 1000)
        approved = course_capacity(store, "ECO1104", "2026-2")["notices"]
        assert len(approved) == 1 and approved[0]["scope"] == "military" and approved[0]["delta"] == 30
    section_results = [section_capacity(row) for row in rows]
    assert len(section_results) == 590
    verified = [row for row in section_results if row["official_quota"]]
    sample, = [row for row in verified if (row["course_code"],row["term"],row["campus"],row["section"],row["lab"])
                == ("ECO1101","2025-2","sinchon","01","00")]
    assert sample["official_quota"]["total"] == 100 and sample["official_demand"]["applicants"] == 116
    assert sample["quota_history"]["state"] == "INSUFFICIENT_HISTORY"
    gaps = [row["conditional_physical_gap"]["gap"] for row in verified if row["conditional_physical_gap"]]
    gap_counts = Counter("spare" if low > 0 else "over" if high < 0 else "mixed_or_zero" for low, high in gaps)
    return {"conditional_gaps": dict(gap_counts), "peak_ram_bytes": getattr(psutil.Process().memory_info(), "peak_wset", None),
            "http_max_ms": max(elapsed), "sources": source_counts, "rooms": dict(Counter(campus for campus, _ in rooms)),
            "buildings_by_room_prefix": dict(Counter(campus + ":" + re.split(r"B?\d", room)[0] for campus, room in rooms)),
            "conflicts": sum(room_capacity(group)["state"] == "CAPACITY_CONFLICT" for group in rooms.values()),
            "parsed_seconds": parsed, "analysis_seconds": perf_counter() - start,
            "http_median_ms": sorted(elapsed)[len(elapsed)//2], "http_p95_ms": sorted(elapsed)[int(len(elapsed)*.95)-1],
            "matches": dict(Counter(row["room_match"] for row in section_results)),
            "official_observations": len(verified), "sample_observed_at": sample["official_quota"]["observed_at"],
            "room_changes": sum(change["type"] == "ROOM_CHANGE" for row in section_results for change in row["room_changes"]),
            "regular_increases": sum(row["quota_history"]["state"] == "OBSERVED_QUOTA_INCREASE" for row in section_results),
            "military_notices": len(approved)}


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=True))
