"""Project the existing official catalogue and local A01/H observations into development."""

import argparse
import csv
import json
import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from collectors.yonsei.room_capacity import read_room_workbook
from scripts.import_ybigta_archive import file_hash
from scripts.local_supabase import DEV_DIR, DEV_ID, ROOT, cli, status
from scripts.parse_syllabus import SENSITIVE
from scripts.phase00_inventory import source_root
from scripts.verify_official_inputs import unique_source


def read_dictionary(path):
    courses = {}
    with path.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            code, name, english = (row[field].strip() for field in ("학정번호", "국문과목명", "영문과목명"))
            names = {"code": code, "name_ko": name, "name_en": english or None}
            if (not re.fullmatch(r"[A-Z]{3}[0-9]{4}", code) or not name
                    or SENSITIVE.search(name + " " + english) or courses.setdefault(code, names) != names):
                raise ValueError("unresolved_official_course_dictionary")
    if not courses:
        raise ValueError("empty_official_course_dictionary")
    return {"sha256": file_hash(path), "courses": list(courses.values())}


def local_evidence(root):
    dictionary = read_dictionary(unique_source(root, "A01"))
    rooms = []
    for ref in ("H01", "H02", "H03"):
        file = unique_source(root, ref)
        rooms.append({"ref": ref, "sha256": file_hash(file),
                      "rows": [row.model_dump() for row in read_room_workbook(file, ref)]})
    return dictionary, rooms


def render_projection(expected, dictionary, rooms):
    def json_value(document):
        encoded = json.dumps(document, ensure_ascii=False).encode().hex()
        return f"convert_from(decode('{encoded}', 'hex'), 'UTF8')::jsonb"

    return f"select private.project_yonsei_catalogue({int(expected)}, {json_value(dictionary)}, {json_value(rooms)}) as result"


def project(expected, dictionary, rooms):
    status(DEV_DIR, DEV_ID)
    with NamedTemporaryFile(dir=DEV_DIR, prefix="yonsei-integrate-", suffix=".sql", delete=False) as temp:
        path = Path(temp.name)
        temp.write(render_projection(expected, dictionary, rooms).encode())
    try:
        return json.loads(cli(DEV_DIR, DEV_ID, "db", "query", "--file", str(path)))["rows"][0]["result"]
    finally:
        path.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--expected-sections", required=True, type=int)
    args = parser.parse_args()
    try:
        print(json.dumps(project(args.expected_sections, *local_evidence(source_root(None, ROOT / ".env")))))
    except (OSError, KeyError, RuntimeError, ValueError) as exc:
        parser.exit(2, f"Catalogue integration failed ({type(exc).__name__}).\n")


if __name__ == "__main__":
    main()
