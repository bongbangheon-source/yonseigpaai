"""Verify and time the actual integrated catalogue on the dedicated loopback development DB."""

import json
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

from fastapi.testclient import TestClient

from apps.api.main import app
from scripts.local_supabase import DEV_DIR, DEV_ID, app_environment, cli, status

SQL = Path(__file__).with_suffix(".sql")
PER_TERM = {"2023-1": [65, 9, 0], "2023-2": [61, 6, 0], "2024-1": [68, 9, 6], "2024-2": [64, 7, 1],
            "2025-1": [66, 8, 2], "2025-2": [71, 5, 1], "2026-1": [69, 12, 4], "2026-2": [63, 7, 1]}


def verify_database():
    rows = json.loads(cli(DEV_DIR, DEV_ID, "db", "query", "--read-only", "--file", str(SQL)))["rows"]
    (data,) = rows
    assert data["terms"] == PER_TERM
    assert (data["integrated"], data["open"], data["cancelled"], data["missing_or_mismatched"]) == (590, 575, 15, 0)
    assert (data["archive_sections"], data["linked_syllabi"], data["room_observations"]) == (70, 10, 499)
    assert data["room_conflicts"] == 2 and data["raw_reviews"] == 0 and data["previous_audits"] == 2
    assert data["audit_courses"] == 582 and data["audit_economics"] == 32 and data["eco1003_i_reviews"] == 0
    assert data["cancelled_review_candidates"] == 12 and data["verified_reviews"] == 0
    assert data["mileage_matches"] == 1 and data["privacy"]
    return data


def query(client, path, **params):
    result = client.get(path, params=params)
    assert result.status_code == 200, (path, result.status_code, result.json().get("code"))
    return result.json()["data"]


def catalogue_requests(client):
    courses, sections = "/v1/catalog/courses", "/v1/catalog/sections"
    first = query(client, sections, q="ECO1003", term="2026-2")
    assert first["items"] and first["latest_observed_term"] == "2026-2"
    assert first["current_term"] is None and first["registration_status"] == "unknown"
    assert {row["course_code"] for row in first["items"]} == {"ECO1003"}
    assert any(row["evidence"] == "verified" for row in first["items"])
    detail = query(client, f"{courses}/ECO1003")
    assert detail["reviews"] == {"state": "not_available", "score": None}
    assert not set(detail["items"][0]) & {"payload", "content_sha256", "source_sha256", "source_id", "review_id"}
    multiple = query(client, f"{courses}/ECO1101")
    assert len({row["term"] for row in multiple["items"]}) > 1
    assert len({(row["section"], row["campus"], row["lab"]) for row in multiple["items"]}) > 1
    target = [row for row in multiple["items"] if row["term"] == "2025-2" and row["campus"] == "sinchon"
              and (row["section"], row["lab"]) == ("01", "00")]
    assert len(target) == 1 and target[0]["mileage"]["source"] == "yonsei_public_mileage_summary"
    assert target[0]["official_quota_status"] == "historical_observation"
    assert target[0]["mileage"]["allocation_cutoff"] is None
    assert sum(row["mileage"] is not None for row in multiple["items"]) == 1
    for code in ("ECO2101", "ECO2102"):
        result = query(client, f"{courses}/{code}")
        assert result["course"]["name_ko"] and result["course"]["level"] == 2
        assert any(row["instructor_names"] for row in result["items"]) and len(result["items"]) > 1
    for code in ("ECO2102", "ECO3131"):
        history = query(client, sections, q=code, term="2024-1", campus="sinchon", history=True)
        closed = [row for row in history["items"] if (row["section"], row["lab"]) == ("01", "00")]
        assert len(closed) == 1 and closed[0]["status"] == "cancelled" and not closed[0]["eligible_for_selection"]
        current = query(client, sections, q=code, term="2024-1", campus="sinchon")
        assert {row["id"] for row in current["items"]} == {
            row["id"] for row in history["items"] if row["status"] == "open"
        }
    course_page = query(client, courses, q="ECO1101")
    assert [row["course_code"] for row in course_page["items"]] == ["ECO1101"] and len(multiple["items"]) > 1
    assert query(client, courses, q=course_page["items"][0]["name_ko"])["items"]
    assert any(not row["syllabus_available"] for row in multiple["items"])
    rules = [query(client, f"{courses}/ECO1003", cohort=year)["requirement_preview"] for year in range(2023, 2027)]
    assert all(rule["state"] == "conditional_preview" and rule["rule_version"] for rule in rules)
    assert len({rule["rule_version"] for rule in rules}) > 1
    professor = next(row["instructor_names"][0] for row in first["items"] if row["instructor_names"])
    matched = query(client, sections, term="2026-2", professor=professor, q="ECO1003")
    assert matched["items"] and all(professor in row["instructors"] for row in matched["items"])
    return {"eco1003_sections": len(first["items"]), "eco1101_sections": len(multiple["items"]),
            "mileage_quota": target[0]["official_quota"], "mileage_applicants": target[0]["mileage"]["applicants"],
            "a13": [{"cohort": case["cohort"], "version": case["rule_version"],
                     "category": case["normalized_category"]} for case in rules]}, professor


def performance(client, professor, samples=5):
    cases = {
        "all_courses": ("/v1/catalog/courses", {}),
        "term_sections": ("/v1/catalog/sections", {"term": "2026-2"}),
        "professor_filter": ("/v1/catalog/sections", {"term": "2026-2", "professor": professor}),
        "course_detail": ("/v1/catalog/courses/ECO2102", {"term": "2026-2"}),
        "course_history": ("/v1/catalog/courses/ECO2102", {}),
        "requirements": ("/v1/catalog/courses/ECO2102", {"cohort": 2026}),
    }
    result = {}
    for name, (path, params) in cases.items():
        query(client, path, **params)
        times = []
        for _ in range(samples):
            started = perf_counter()
            query(client, path, **params)
            times.append((perf_counter() - started) * 1000)
        result[name] = {"samples": samples, "median_ms": round(median(times), 1), "max_ms": round(max(times), 1)}
    return result


def main():
    settings = status(DEV_DIR, DEV_ID)
    env = app_environment()
    assert env["STUDENT_SUPABASE_URL"] == settings["API_URL"]
    assert env["STUDENT_SUPABASE_PUBLISHABLE_KEY"] == settings["PUBLISHABLE_KEY"]
    database = verify_database()
    with patch.dict("os.environ", env), TestClient(app) as client:
        scenario, professor = catalogue_requests(client)
        timings = performance(client, professor)
    print(json.dumps({"database": database, "scenarios": scenario, "timing": timings}, ensure_ascii=True))


if __name__ == "__main__":
    main()
