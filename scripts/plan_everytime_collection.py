"""Prepare private Everytime lookup checkpoints from the local Yonsei catalogue."""

import argparse
import json
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from tempfile import NamedTemporaryFile

from collectors.common.course_matching import normalized
from scripts.audit_everytime_matching import catalogue_offerings, read_catalogue_rows
from scripts.local_supabase import ROOT


def build_plan(rows):
    divisions = defaultdict(list)
    for item in catalogue_offerings(rows):
        divisions[item.id].append(item)

    sections, searches = [], {}
    for identity, versions in sorted(divisions.items()):
        item = versions[0]
        entry = {"section_key": identity, "collection_status": "not_attempted", "review_search": None}
        sections.append(entry)
        if len(versions) > 1:
            entry["eligibility"] = "yonsei_snapshot_conflict"
            continue
        if not item.open:
            entry["eligibility"] = "not_open"
            continue
        entry.update(eligibility="open", timetable_scope={
            "term": item.term, "campus": item.campus, "course_code": item.course_code,
            "section": item.section, "lab": item.lab,
        })
        if len(item.instructor_names) != 1:
            entry["review_match"] = "needs_review"
            continue
        instructor = item.instructor_names[0]
        lookup = "\0".join(map(normalized, (item.title, instructor)))
        key = sha256(lookup.encode()).hexdigest()
        entry["review_search"] = key
        search = searches.setdefault(key, {"title": item.title, "instructor": instructor, "course_codes": set(),
                                           "section_keys": []})
        search["course_codes"].add(item.course_code)
        search["section_keys"].append(identity)

    for search in searches.values():
        search["course_codes"] = sorted(search["course_codes"])
        search["requires_code_review"] = len(search["course_codes"]) > 1
    return {"source": "yonsei_public_catalogue", "sections": sections, "review_searches": searches}


def save_plan(plan):
    parent = ROOT / "artifacts/private"
    directory = parent / "everytime-edge"
    if not directory.resolve().is_relative_to(parent.resolve()):
        raise ValueError("checkpoint_outside_private_directory")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "seed-coverage.json"
    if path.is_symlink() or not path.resolve().is_relative_to(directory.resolve()):
        raise ValueError("invalid_checkpoint_path")
    content = json.dumps(plan, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    with NamedTemporaryFile(dir=directory, mode="w", encoding="utf-8", newline="\n", delete=False) as output:
        temporary = Path(output.name)
        output.write(content)
    try:
        path.hardlink_to(temporary)
    except FileExistsError:
        return "unchanged" if path.read_text(encoding="utf-8") == content else "existing_checkpoint_preserved"
    finally:
        temporary.unlink()
    return "initialized"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--initialize", action="store_true", help="Write the seed checkpoint under artifacts/private.")
    args = parser.parse_args()
    try:
        plan = build_plan(read_catalogue_rows())
        sections, searches = plan["sections"], plan["review_searches"]
        report = {
            "section_count": len(sections), "eligibility": Counter(row["eligibility"] for row in sections),
            "collection_status": Counter(row["collection_status"] for row in sections),
            "review_search_count": len(searches),
            "review_search_conflicts": sum(row["requires_code_review"] for row in searches.values()),
            "open_sections_without_single_instructor": sum(row.get("review_match") == "needs_review" for row in sections),
        }
        if args.initialize:
            report["checkpoint"] = save_plan(plan)
        print(json.dumps(report, sort_keys=True))
    except (OSError, ValueError, RuntimeError):
        parser.exit(2, "Lookup planning failed for the local development catalogue.\n")


if __name__ == "__main__":
    main()
