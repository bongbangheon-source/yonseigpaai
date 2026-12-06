"""Review local archive observations against existing Yonsei catalogue snapshots."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

from collectors.common.course_matching import Observation, Offering, match, normalized
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, cli, status

CATALOGUE_QUERY = """
select resource_key as id, item->>'term' as term, item->>'campus' as campus,
       item->>'course_code' as course_code, item->>'section_code' as section, item->>'lab_code' as lab,
       item->>'name' as title, item->>'instructors' as instructor_names, item->>'status' as status,
       source_observed_at, payload->>'source_sha256' as source_sha256
from private.latest_yonsei_catalogue_sections
cross join lateral (select payload->'normalized' as item) normalized
where payload#>>'{scope,department}' = 'ECON' and item->>'status' in ('open', 'cancelled')
order by resource_key
"""
OBSERVATION_FIELDS = {"kind", "title", "instructor_name", "term", "campus", "course_code", "section", "lab"}


def catalogue_offerings(rows):
    return [
        Offering(id=row["id"], university="YONSEI", course_code=row["course_code"], term=row["term"],
                 campus=row["campus"], section=row["section"], lab=row["lab"], title=row["title"],
                 instructor_names=tuple(name.strip() for name in re.split(r"[,/·\n]", row["instructor_names"] or "")
                                        if name.strip()), open=row["status"] == "open")
        for row in rows
    ]


def read_catalogue_rows():
    status(DEV_DIR, DEV_ID)
    return json.loads(cli(DEV_DIR, DEV_ID, "db", "query", "--read-only", CATALOGUE_QUERY))["rows"]


def audit_matches(rows, observations):
    offerings = catalogue_offerings(rows)
    report = []
    for item in observations:
        if (not isinstance(item, dict) or not item.keys() <= OBSERVATION_FIELDS | {"archive_ref"}
                or not all(isinstance(value, str) and 0 < len(value) <= 120 for value in item.values())
                or not re.fullmatch(r"[DE][0-9]{2}(?:-[0-9]{1,2})?", item.get("archive_ref", ""))
                or item.get("kind") not in {"review", "section"}
                or (item["kind"] == "review" and not {"title", "instructor_name"} <= item.keys())):
            raise ValueError("invalid_archive_observation")
        observation = Observation(university="YONSEI", **{key: item[key] for key in OBSERVATION_FIELDS & item.keys()})
        candidates = [row for row in offerings
                      if (not observation.title or normalized(row.title) == normalized(observation.title))
                      and (not observation.course_code or row.course_code == observation.course_code)
                      and (not observation.instructor_name or normalized(observation.instructor_name) in {
                          normalized(name) for name in row.instructor_names
                      })]
        resolution = match(observation, candidates)
        targets = set(resolution["targets"])
        sources = [row for row in candidates if row.id in targets]
        report.append({
            "archive_ref": item["archive_ref"], "kind": observation.kind, "status": "needs_review",
            "method": resolution["method"], "exact_section_key": resolution["method"] == "exact_section",
            "candidate_sections": len(targets),
            "candidate_course_codes": sorted({row.course_code for row in sources}),
            "candidate_terms": sorted({row.term for row in sources}),
            "candidate_campuses": sorted({row.campus for row in sources}),
        })
    return {
        "source": "archived_screen", "catalogue_sections": len({row.id for row in offerings}),
        "catalogue_versions": len(offerings), "campuses": dict(sorted(Counter(row.campus for row in offerings).items())),
        "term_count": len({row.term for row in offerings}), "observations": report,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("observations", type=Path, help="Structured evidence in artifacts/private")
    args = parser.parse_args()
    try:
        path = args.observations.resolve(strict=True)
        if not path.is_relative_to(ROOT / "artifacts/private"):
            parser.error("Select a file inside artifacts/private.")
        with path.open("rb") as stream:
            content = stream.read(65537)
        if len(content) > 65536:
            raise ValueError("archive_observations_too_large")
        observations = json.loads(content)
        if not isinstance(observations, list):
            parser.error("Expected a list of archive observations.")
        print(json.dumps(audit_matches(read_catalogue_rows(), observations)))
    except (OSError, ValueError, RuntimeError):
        parser.exit(2, "Archive matching audit could not be completed. Check the input and local development stack.\n")


if __name__ == "__main__":
    main()
