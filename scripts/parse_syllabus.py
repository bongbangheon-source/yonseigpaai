"""Parse Yonsei syllabus PDFs locally. Export only filtered academic fields."""

import argparse
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

import pymupdf

ASSESSMENT = ("midterm", "final", "quiz", "individual", "team", "attendance", "other")
LABELS = ("중간시험", "기말시험", "퀴즈", "개인과제", "팀과제", "출석", "기타")
SENSITIVE = re.compile(
    r"학\s*번|성\s*명|이\s*메\s*일|연\s*락\s*처|전\s*화\s*번\s*호|출\s*력\s*(?:자|인|정\s*보|일\s*시)"
    r"|\b(?:student\s*(?:id|name|number)|printed\s*by|e-?mail|phone)\b"
    r"|[\w.+-]+\s*@\s*[\w.-]+|(?<!\d)\d{8,}(?!\d)"
    r"|(?<!\d)(?:\+82[ .-]?)?0?\d{1,3}[ .-]\d{3,4}[ .-]\d{4}(?!\d)",
    re.IGNORECASE,
)
DATE = r"\d{4}-\d{2}-\d{2}"
BODY_ITEM = re.compile(
    r"(?P<label>중간(?:시험|고사)?|기말(?:시험|고사)?|퀴즈|(?:온라인)?개인과제|매주과제|"
    r"팀과제|출석)\s*\(?\s*(?P<number>\d+(?:\.\d+)?)\s*(?P<unit>%|점)"
)
BODY_KEYS = dict(zip(LABELS, ASSESSMENT, strict=True))
BODY_KEYS.update({"중간": "midterm", "중간고사": "midterm", "기말": "final", "기말고사": "final",
                  "온라인개인과제": "individual", "매주과제": "individual"})


def safe(value):
    return bool(value and not SENSITIVE.search(value)
                and not re.match(r"^\d+\s*/\s*\d+\s+", value))


def evidence(page, y, value):
    return {"page": page, "y": round(y, 1), "value": value}


def blocks(document):
    lines = []
    for page in document:
        for _, y, _, _, value, _, block_type in page.get_text("blocks", sort=True):
            if block_type == 0 and value.strip():
                lines.append((page.number + 1, y, " ".join(value.split())))
    return lines


def assessment_table(lines):
    for i, (page, y, value) in enumerate(lines):
        if not all(label in value for label in LABELS):
            continue
        ordered = sorted(zip(LABELS, ASSESSMENT, strict=True), key=lambda pair: value.index(pair[0]))
        for p, yy, line in lines[i + 1:i + 5]:
            if p != page or yy - y > 42:
                break
            if re.fullmatch(r"(?:\d+(?:\.\d+)?\s*%\s*){7}", line):
                values = re.findall(r"(\d+(?:\.\d+)?)\s*%", line)
                return evidence(p, yy, dict(zip((key for _, key in ordered), values, strict=True)))
    return None


def body_assessment(lines, table):
    for page, y, line in lines:
        matches = list(BODY_ITEM.finditer(re.sub(r"\s+", "", line)))
        if len(matches) < 2:
            continue
        units = {match["unit"] for match in matches}
        values = {BODY_KEYS[m["label"]]: Decimal(m["number"]) for m in matches}
        if len(units) != 1 or len(values) != len(matches):
            continue
        denominator = re.search(r"(\d+)점\s*만점", line)
        total = (Decimal(denominator[1]) if denominator else Decimal(100))
        normalized = {key: amount * 100 / total for key, amount in values.items()} if total else {}
        if normalized and (units == {"%"} or denominator or sum(values.values()) == 100):
            conflicts = sorted(key for key, amount in normalized.items()
                               if table and amount != Decimal(table["value"][key]))
            return evidence(page, y, {key: str(v) for key, v in normalized.items()}), conflicts
    return None, []


def extract_fields(lines):
    cover = [(p, y, s) for p, y, s in lines if p == 1]
    header = next(((p, y, s) for p, y, s in cover if "학정번호-분반번호" in s), None)
    identity = re.search(r"학정번호-분반번호\s*([A-Z]{3}\d{4})-(\d+)", header[2]) if header else None
    term = next((m for _, _, s in cover
                 if (m := re.search(r"(\d{4})\s*학년도\s*([12])\s*학기", s))), None)
    modified = next((evidence(p, y, m[1]) for p, y, s in cover
                     if (m := re.search(r"(?:최초)?수정일\s*(" + DATE + r"\s+\d{2}:\d{2}:\d{2})", s))), None)
    cover_type = next((evidence(p, y, m[1]) for p, y, s in cover
                       if (m := re.search(r"평가유형\s*(절대평가|상대평가|P/NP)", s))), None)
    body_type = next((evidence(p, y, m[1]) for p, y, s in lines if p > 1
                      and (m := re.search(r"(상대평가|절대평가)(?:함|로\s*평가|를\s*적용)", s))), None)
    table = assessment_table(lines)
    filtered = [(p, y, s) for p, y, s in lines if safe(s)]
    body, different_scores = body_assessment(filtered, table)
    flags = []
    if not table:
        flags.append("assessment_missing")
    elif sum(map(Decimal, table["value"].values())) != 100:
        flags.append("assessment_sum")
    if different_scores:
        flags.append("assessment_weights_conflict")
    if cover_type and body_type and cover_type["value"] != body_type["value"]:
        flags.append("grading_type_conflict")

    goals, overview, assignments, prerequisites, restrictions, exams, weeks = [], [], [], [], [], [], []
    goal_start = min((y for _, y, s in cover if re.search(r"\d+\.\s*한국어", s)), default=560)
    for page, y, value in lines:
        compact = re.sub(r"\s+", "", value)
        if re.search(r"과목.*중복.*수강할수없|과목.*중복.*수강불", compact):
            prior = re.search(r"\b[A-Z]{3,5}\s*\d{4}\b", value)
            entry = evidence(page, y, {"kind": "prior_course_exclusion",
                                       "course_code": prior[0] if prior else None})
            if not any(item["value"] == entry["value"] for item in restrictions):
                restrictions.append(entry)
        if not safe(value):
            continue
        if "동영상(중복수강불가)" in compact and page == 1 and "강의실" in compact:
            restrictions.append(evidence(page, y, {"kind": "video_overlap_disallowed"}))
        if page == 1 and y >= goal_start:
            objective = re.search(r"\d+\.\s*한국어\s+(.+)", value)
            if objective:
                goals.append(evidence(page, y, objective[1]))
        if (page == 1 and 320 <= y < goal_start
                and not re.match(r"교과목개요|수업목표|교재|연구실", value)):
            overview.append(evidence(page, y, value))
        if re.search(r"^group\s+project\b|^(?:팀|조별)\s*(?:과제|프로젝트|발표).*제출", value, re.IGNORECASE):
            assignments.append(evidence(page, y, {"kind": "team_project"}))
        elif (page <= 3 and re.search(r"과제.*(?:제출|매주)|\bweekly\s+assignment\b",
                                     value, re.IGNORECASE)
              and not re.search(r"교수학습|과제명/프로젝트명|장애학생지원|재량|지원학생", value)):
            assignments.append(evidence(page, y, {"kind": "assignment_mentioned"}))
        if (match := re.search(r"선수추천과목\s*(.*?)\s*온라인강의사이트", value)) and match[1].strip():
            english = re.findall(r"([^()]+)\((Pre-requisite|Recommended)\)", match[1], re.IGNORECASE)
            if english:
                prerequisites.extend(evidence(page, y, {
                    "kind": "required" if tag.lower() == "pre-requisite" else "recommended",
                    "text": name.strip(),
                }) for name, tag in english)
                continue
            parts = re.split(r"\s*/\s*(?:권장|추천)\s*:\s*", match[1])
            category = "required" if parts[0].startswith("필수:") else "recommended"
            prerequisites.append(evidence(page, y, {"kind": category,
                                                   "text": parts[0].removeprefix("필수:").strip()}))
            if len(parts) == 2 and parts[1]:
                prerequisites.append(evidence(page, y, {"kind": "recommended", "text": parts[1]}))
        elif "선수과목" in compact and page > 1:
            category = "required" if re.search(r"요구|필수|반드시", compact) else "stated_prerequisite"
            prerequisites.append(evidence(page, y, {"kind": category, "text": value}))
        if (week := re.match(r"(\d+)\s*주\s+(" + DATE + r")\s+(" + DATE + r")\s*(.*)", value)):
            topic = re.split(r"\s*\(\d{1,2}\.\d{1,2}\.", week[4], maxsplit=1)[0].strip()
            weeks.append(evidence(page, y, {"week": int(week[1]), "start": week[2], "end": week[3],
                                            "topic": topic or None}))
        if not re.match(r"\d+\s*주", value):
            reverse = list(re.finditer(
                r"(\d{1,2}월\s*\d{1,2}일(?:[월화수목금토일]요일)?\s*\d{1,2}시)"
                r"\s*(중간(?:시험|고사)|기말(?:시험|고사))", value
            ))
            if reverse:
                exams.extend(evidence(page, y, {"kind": exam[2], "date_text": exam[1]})
                             for exam in reverse)
                continue
            for exam in re.finditer(
                r"(중간(?:시험|고사)|기말(?:시험|고사))\s*[:：]?\s*("
                r"\d{1,2}월\s*\d{1,2}일(?:\s*\([^)]{1,4}\))?"
                r"(?:\s*\d{1,2}(?:\s*~\s*\d{1,2}교시|시))?)", value
            ):
                exams.append(evidence(page, y, {"kind": exam[1], "date_text": exam[2]}))
    teamwork = True if (any(x["value"]["kind"] == "team_project" for x in assignments)
                        or (table and Decimal(table["value"]["team"]) > 0)) else None
    if teamwork and table and Decimal(table["value"]["team"]) == 0:
        flags.append("teamwork_table_text_conflict")
    return {
        "course_code": identity[1] if identity else None,
        "section_code": identity[2] if identity else None,
        "term": f"{term[1]}-{term[2]}" if term else None,
        "identity_locator": {"page": header[0], "y": round(header[1], 1)} if header else None,
        "modified": modified, "overview": overview, "objectives": goals,
        "assessment": {"table": table, "body": body, "weights_conflict": different_scores,
                       "cover_type": cover_type, "body_type": body_type},
        "teamwork_presence": teamwork, "assignments": assignments, "prerequisites": prerequisites,
        "restrictions": restrictions, "exams": exams, "weekly_plan": weeks, "flags": flags,
        "suppressed_blocks": len(lines) - len(filtered),
    }


def parse_pdf(path, catalog):
    with path.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    with pymupdf.open(path) as doc:
        lines = blocks(doc)
        result = extract_fields(lines)
        result["page_count"] = len(doc)
    candidates = [
        row["section_key"] for row in catalog["sections"]
        if all(row["normalized"][key] == result[key] for key in ("course_code", "section_code", "term"))
    ]
    result.update(source=path.name[:3], source_sha256=checksum, section_candidates=candidates)
    if len(candidates) != 1:
        result["flags"].append("section_match_unresolved")
    if not lines:
        result["flags"].append("no_text_layer")
    return result


def latest_revision(revisions):
    ordered = sorted((r for r in revisions if r["modified"]), key=lambda r: r["modified"]["value"])
    if not ordered or len(ordered) != len(revisions):
        return None
    latest = ordered[-1]
    if any(r["modified"]["value"] == latest["modified"]["value"]
           and r["source_sha256"] != latest["source_sha256"] for r in ordered[:-1]):
        return None
    return latest


def main():
    from scripts.import_catalog import read_catalog

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("pdfs", nargs="+", type=Path)
    args = parser.parse_args()
    catalog = read_catalog(args.catalog)
    for path in args.pdfs:
        print(json.dumps(parse_pdf(path, catalog), ensure_ascii=False))


if __name__ == "__main__":
    main()
