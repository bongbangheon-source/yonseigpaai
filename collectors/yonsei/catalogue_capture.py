"""Normalize public course rows from the catalogue's own search response."""

import hashlib
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from tempfile import mkdtemp

from scripts.import_catalog import section, text
from scripts.parse_syllabus import SENSITIVE

SCOPE = {"term": "2026-2", "campus": "sinchon", "department": "ECON"}
REGULAR_TERMS = tuple(f"{year}-{semester}" for year in range(2023, 2027) for semester in (1, 2))
CAMPUS_LABELS = {"sinchon": "신촌", "international": "국제"}
DEPARTMENTS = {"경제학부", "경제학전공", "상경대학 경제학전공"}
PUBLIC_IDENTIFIERS = ("syy", "smtDivCd", "subjtnb", "corseDvclsNo", "prctsCorseDvclsNo")
REVIEWED_RAW_FIELDS = {
    "hy": r"[1-6, /~\-]{1,24}",
    "medcHyLisup": r"[1-6, /~\-]{1,24}",
    "timtbDplctPermKindCd": r"[A-Z0-9]{1,8}",
    "chngPosblYn": r"[YN01]",
    "cgprfNndsYn": r"[YN01]",
}
REVIEWED_RAW_SCHEMA = "yonsei-catalogue-public-fields-v1"
SOURCE_URL = "https://underwood1.yonsei.ac.kr/com/lgin/SsoCtr/initExtPageWork.do?link=handbList&locale=ko"
PORTAL_COLUMNS = {
    "campsDivNm": "campus",
    "estblDeprtNm": "department",
    "cdt": "credits",
    "subjtNm": "name",
    "rmvlcYn": "cancellation",
    "cgprfNm": "instructors",
    "lctreTimeNm": "schedule",
    "lecrmNm": "room",
    "srclnLctreLangDivNm": "language",
    "srclnLctreYnNm": "delivery",
    "gradeEvlMthdDivNm": "grading",
    "subsrtDivNm": "category",
    "hy": "year",
}


def catalogue_rows(document):
    rows = document.get("dsSles251") if isinstance(document, dict) else None
    return rows if isinstance(rows, list) else None


def normalize_course_rows(rows, campus="sinchon", term=SCOPE["term"]):
    if term not in REGULAR_TERMS or campus not in CAMPUS_LABELS:
        raise ValueError("unexpected_course_scope")
    year, semester = term.split("-")
    normalized = {}
    for row_number, row in enumerate(rows, 1):
        if not isinstance(row, dict):
            raise TypeError("unexpected_course_row")
        raw = {field: text(row.get(portal)) for portal, field in PORTAL_COLUMNS.items()}
        if (text(row.get("syy")) != year or text(row.get("smtDivCd")) not in {semester, semester + "0"}
                or " ".join(raw["department"].split()) not in DEPARTMENTS):
            raise ValueError("unexpected_course_scope")
        raw["term"] = f"{term}학기"
        raw["section_key"] = "-".join(text(row.get(key)) for key in (
            "subjtnb", "corseDvclsNo", "prctsCorseDvclsNo",
        ))
        if "rmvlcYn" not in row:
            raise ValueError("missing_cancellation")
        raw["cancellation"] = {"0": "N", "1": "Y"}.get(raw["cancellation"], raw["cancellation"])
        item = section(raw)
        item["schedule_raw"] = raw["schedule"] or None
        if item["campus"] != campus or item["status"] == "unresolved":
            raise ValueError("unexpected_campus_or_status")
        if SENSITIVE.search(json.dumps(item, ensure_ascii=False)):
            raise ValueError("course_text_requires_review")
        key = f"{item['term']}|{item['campus']}|{raw['section_key']}"
        if key in normalized and normalized[key]["normalized"] != item:
            raise ValueError("conflicting_course_rows")
        normalized.setdefault(key, {"section_key": key, "row": row_number, "normalized": item})
    return list(normalized.values())


def preserve_reviewed_fields(rows, sections, *, scope, observed_at, body_hash):
    """Save structured public fields while withholding all unreviewed values."""
    normalized_fields = set(PUBLIC_IDENTIFIERS) | PORTAL_COLUMNS.keys()
    reviewed = normalized_fields | REVIEWED_RAW_FIELDS.keys()
    evidence = []
    for index, row in enumerate(rows, 1):
        fields = {}
        for key, pattern in REVIEWED_RAW_FIELDS.items():
            value = row.get(key)
            raw = str(value) if type(value) in {int, str} else ""
            state = ("NOT_COLLECTED" if key not in row else "FIELD_EMPTY" if value in (None, "") else
                     "UNINTERPRETED" if re.fullmatch(pattern, raw) else "WITHHELD")
            fields[key] = {"state": state}
            if state == "UNINTERPRETED":
                fields[key]["value"] = raw
        withheld = sorted(key for key in row.keys() - reviewed if re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_]{0,63}", key))
        evidence.append({"row": index, "identity": {key: str(row[key]) for key in PUBLIC_IDENTIFIERS},
                         "structured_fields": fields, "withheld_field_names": withheld})
    normalized = json.dumps(sections, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return {"schema": REVIEWED_RAW_SCHEMA, "public_entry_url": SOURCE_URL, "scope": scope,
            "observed_at": observed_at, "response_state": "verified_public_catalogue_rows",
            "retention": "reviewed_fields_only", "original_sha256": body_hash,
            "normalized_sha256": hashlib.sha256(normalized).hexdigest(), "rows": evidence}


def save_catalogue_capture(body, rows, campus, term=SCOPE["term"]):
    sections = normalize_course_rows(rows, campus, term)
    root = Path(__file__).resolve().parents[2] / "artifacts/private"
    root.mkdir(exist_ok=True, parents=True)
    directory = Path(mkdtemp(prefix="yonsei-catalogue-", dir=root))
    capture = {
        "source": "yonsei_public_catalogue",
        "observed_at": datetime.now(UTC).isoformat(),
        "scope": {**SCOPE, "term": term, "campus": campus},
        "source_sha256": hashlib.sha256(body).hexdigest(),
        "sections": sections,
    }
    reviewed = preserve_reviewed_fields(rows, sections, scope=capture["scope"],
                                       observed_at=capture["observed_at"], body_hash=capture["source_sha256"])
    reviewed_path = directory / "reviewed-fields.json"
    reviewed_body = json.dumps(reviewed, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    reviewed_path.write_bytes(reviewed_body)
    capture["reviewed_fields"] = {"file": reviewed_path.name, "sha256": hashlib.sha256(reviewed_body).hexdigest()}
    path = directory / "catalogue.json"
    path.write_text(json.dumps(capture, ensure_ascii=False), encoding="utf-8")
    return {"file": f"{directory.name}/{path.name}", "sections": len(capture["sections"]),
            "courses": len({row["normalized"]["course_code"] for row in capture["sections"]})}
