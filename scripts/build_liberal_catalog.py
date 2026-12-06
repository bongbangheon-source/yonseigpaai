"""Extract the public Yonsei liberal arts catalogues from A06 and A07."""

import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

import pymupdf

CODE = re.compile(r"[A-Z]{3}[0-9]{4}")
SECTIONS = {
    ("대학교양 교과목",): "대학교양",
    ("교육 교과목",): None,  # The RC prefix is stored as a separate PDF line.
    ("자율선택 교과목",): "자율선택",
    ("Underwood International College",): None,
}


def title_key(value):
    return "".join(value.casefold().split())


def build(path, *, include_titles=False):
    recognized = []
    entries = {}
    category = None
    previous_line = ""
    with pymupdf.open(path) as document:
        for page in document.pages(413, 450):
            for block in page.get_text("dict")["blocks"]:
                for line in block.get("lines", ()):
                    spans = [span for span in line["spans"] if span["text"].strip() and span["size"] >= 8.4]
                    heading = tuple(sorted(span["text"].strip() for span in spans if span["size"] >= 10))
                    if heading in SECTIONS:
                        category = SECTIONS[heading]
                        recognized.append(heading)
                        continue
                    if category is not None:
                        for index, span in enumerate(spans):
                            code = span["text"].strip()
                            if (span["font"] == "CIDFont+F5" and abs(span["size"] - 8.5) < 0.05
                                    and CODE.fullmatch(code)):
                                source = {"category": category, "page": page.number + 1}
                                if include_titles:
                                    prefix = " ".join(item["text"] for item in spans[:index]).strip()
                                    source["title"] = title_key(prefix or previous_line)
                                if code in entries and source["category"] != entries[code]["category"]:
                                    raise ValueError("Conflicting A06 course headings")
                                entries.setdefault(code, source)
                    if spans:
                        previous_line = " ".join(span["text"].strip() for span in spans)
    if recognized != list(SECTIONS) or not entries:
        raise ValueError("Unexpected A06 liberal arts section layout")
    with path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return {"source": "A06", "sha256": digest, "year": 2025, "courses": entries}


def published_titles(path):
    titles = defaultdict(set)
    with pymupdf.open(path) as document:
        for page_no, expected_areas in (
            (196, ("문학과예술", "인간과역사", "언어와표현", "가치와윤리", "국가와사회", "지역과세계", "논리와수리", "자연과우주")),
            (197, ("", "생명과환경", "정보와기술", "체육과건강")),
        ):
            tables = document[page_no - 1].find_tables().tables
            (rows,) = [table.extract() for table in tables if table.col_count == 3]
            if rows[0] != ["구분", None, "교과목명"] or tuple(row[1] for row in rows[2 if page_no == 196 else 1:]
                                                                   if row[1] in expected_areas) != expected_areas:
                raise ValueError("Unexpected A07 liberal arts table layout")
            for group, area, names in rows[1:]:
                category = "자율선택" if group == "자율선택" else "대학교양" if area in expected_areas else None
                if category and names:
                    for name in names.split(","):
                        key = title_key(name)
                        if key:
                            titles[key].add((category, page_no))
    return titles


def link_titles(identity, titles):
    counts = Counter(row["title"] for row in identity.values())
    linked = {}
    for code, row in identity.items():
        title = row["title"]
        matches = titles.get(title, ())
        if title and counts[title] == 1 and {category for category, _ in matches} == {row["category"]}:
            linked[code] = {"title": title, "identity_page": row["page"],
                            "category": row["category"], "page": min(page for _, page in matches)}
    return linked


def build_2026(identity_path, publication_path):
    identity = build(identity_path, include_titles=True)
    courses = link_titles(identity.pop("courses"), published_titles(publication_path))
    if not courses:
        raise ValueError("No unambiguous course titles found in A07")
    with publication_path.open("rb") as source:
        digest = hashlib.file_digest(source, "sha256").hexdigest()
    return {"source": "A07", "year": 2026, "sha256": digest, "identity_source": identity, "courses": courses}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--following-year", type=Path)
    args = parser.parse_args()
    catalogue = build_2026(args.source, args.following_year) if args.following_year else build(args.source)
    args.output.write_text(json.dumps(catalogue, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
