"""Audit a local YBIGTA archive without serializing review, sentence or label text."""

import json
import re
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
from unicodedata import normalize

from ml.review_data import PII

FILES = ("README.md", "audit_summary.json", "course_coverage.json", "reprocess.py",
         "reviews.jsonl", "sentences.jsonl", "training_labels.jsonl")
TERMS = {"1학기": "1", "2학기": "2", "여름": "summer", "겨울": "winter"}
TOPICS = {"수업 내용": "course_content", "로드": "workload", "교수님 강의스타일 및 강의력": "teaching",
          "시험 출제 스타일": "exam_style", "학점": "grading"}
COURSE = re.compile(r"[A-Z]+[0-9]+")
SECTION = re.compile(r"([A-Z]+[0-9]+)-([0-9]+)-([0-9]+)")
SOURCE_ID = re.compile(r"[0-9a-f]{24}")
RATES = {20, 40, 60, 80, 100}
TOKENS = {
    "grade": re.compile(r"(?<![A-Za-z0-9])[A-Fa-f][+\-−0](?![A-Za-z0-9])"),
    "range": re.compile(r"\d+\s*[~～–—-]\s*\d+"),
    "percent": re.compile(r"\d+(?:\.\d+)?\s*[%％]"),
    "decimal": re.compile(r"\d+\.\d+"),
    "negation": re.compile(r"않|없|못|아니|\bnot\b", re.IGNORECASE),
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique_object(pairs):
    value = dict(pairs)
    require(len(value) == len(pairs), "duplicate_json_key")
    return value


def records(path):
    with path.open(encoding="utf-8-sig") as source:
        for number, text in enumerate(source, 1):
            try:
                row = json.loads(text, object_pairs_hook=unique_object)
                require(isinstance(row, dict), "expected_object")
            except ValueError:
                raise ValueError(f"invalid_jsonl:{path.name}:{number}") from None
            yield row


def clean(text):
    return " ".join(normalize("NFC", text).split())


def stable(value):
    return sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


def manifest(directory):
    files = {}
    for name in FILES:
        path = directory / name
        with path.open("rb") as source:
            files[name] = {"bytes": path.stat().st_size, "sha256": file_digest(source, "sha256").hexdigest()}
    return files


def validate_text(raw, prepared, token_counts):
    require(isinstance(raw, str) and bool(raw.strip()) and clean(raw) == prepared, "invalid_text_normalization")
    for name, pattern in TOKENS.items():
        original = ["".join(token.split()) for token in pattern.findall(raw)]
        derived = ["".join(token.split()) for token in pattern.findall(prepared)]
        require(original == derived, "protected_text_token_changed")
        token_counts[name] += len(original)


def review_identity(row):
    return (row["year"], row["semester_raw"], row["rate_raw"], row["content_raw"])


def read_reviews(path, token_counts):
    reviews, within, cross = {}, defaultdict(list), defaultdict(list)
    for index, row in enumerate(records(path)):
        rid, code = row["review_id"], row["source_lecture_code"]
        require(isinstance(rid, str) and SOURCE_ID.fullmatch(rid) and rid not in reviews, "invalid_review_identity")
        require(type(row["source_row_index"]) is int and row["source_row_index"] == index, "invalid_row_index")
        parts = SECTION.fullmatch(code)
        require(parts and parts.groups() == (row["course_code"], row["section_code"], row["lab_code"]),
                "invalid_section_code")
        require(row["alternate_code_raw"] in (None, code), "conflicting_alternate_code")
        year, semester, rate, text = review_identity(row)
        require(type(year) is int and 1900 <= year <= 2100 and semester in TERMS
                and row["term"] == f"{year}-{TERMS[semester]}" and type(rate) is int and rate in RATES
                and row["rating_5_inferred"] == rate / 20, "invalid_term_or_rating")
        require(row["source"] == "YBIGTA_archive_2024" and row["instructor"] is None and row["campus"] is None,
                "unexpected_archive_source_or_attribution")
        validate_text(text, row["content_clean"], token_counts)
        reviews[rid] = row
        within[(code, *review_identity(row))].append(row)
        cross[(row["course_code"], *review_identity(row))].append(row)

    for key, group in within.items():
        digest = stable(key)
        for index, row in enumerate(group):
            require((row["duplicate_candidate_group"], row["duplicate_candidate_count"]) == (digest, len(group))
                    and row["is_duplicate_candidate_representative"] is (index == 0), "invalid_duplicate_candidate")
    for key, group in cross.items():
        digest = stable(key)
        codes = sorted({row["source_lecture_code"] for row in group})
        for row in group:
            require((row["cross_section_candidate_group"], row["cross_section_candidate_codes"],
                     row["cross_section_candidate_count"]) == (digest, codes, len(group)), "invalid_cross_candidate")
    return reviews, within, cross


def read_sentences(path, reviews, token_counts):
    offsets, counts, ids = {}, Counter(), set()
    exact_text = defaultdict(list)
    inherited = ("source_lecture_code", "course_code", "term", "rate_raw", "is_duplicate_candidate_representative")
    for row in records(path):
        rid, sid = row["review_id"], row["sentence_id"]
        review = reviews.get(rid)
        require(review is not None and sid not in ids and type(row["sentence_index"]) is int
                and row["sentence_index"] == counts[rid] and sid == f"{rid}:{counts[rid]:04d}", "invalid_sentence_identity")
        require(all(row[key] == review[key] for key in inherited), "invalid_sentence_inheritance")
        begin, end = row["char_start"], row["char_end_exclusive"]
        last, original = offsets.get(rid, 0), review["content_raw"]
        require(type(begin) is int and type(end) is int and last <= begin < end <= len(original)
                and not original[last:begin].strip() and original[begin:end] == row["content_raw"],
                "invalid_sentence_span")
        validate_text(row["content_raw"], row["content_clean"], token_counts)
        require(row["segmentation_method"] == "conservative_punctuation_v1", "unexpected_segmentation_method")
        indices = exact_text[(review["source_lecture_code"], row["content_raw"])]
        indices.append(sid)
        ids.add(sid)
        counts[rid] += 1
        offsets[rid] = end
    require(all(rid in offsets and not row["content_raw"][offsets[rid]:].strip()
                for rid, row in reviews.items()), "uncovered_review_text")
    return counts, exact_text


def review_spans(reviews, text):
    spans = []
    for review in reviews:
        original = review["content_raw"]
        start = original.find(text)
        while start >= 0:
            spans.append((review["review_id"], start, start + len(text)))
            start = original.find(text, start + 1)
    return spans


def read_labels(path, reviews, exact_text, token_counts):
    by_section = defaultdict(list)
    for review in reviews.values():
        by_section[review["source_lecture_code"]].append(review)
    statuses, topics = Counter(), Counter()
    exact_count = 0
    for index, label in enumerate(records(path), 1):
        text = label["sentence_raw"]
        validate_text(text, label["sentence_clean"], token_counts)
        topic = label["topic_raw"]
        require(type(label["label_id"]) is int and label["label_id"] == index
                and label["source"] == "YBIGTA_train_dataset.csv" and label["label_status"] == "legacy_unverified"
                and topic in TOPICS and label["topic_key"] == TOPICS[topic], "invalid_legacy_label")
        codes = label["source_lecture_code_candidates"]
        require(isinstance(codes, list) and codes == sorted(set(codes))
                and all(code in by_section for code in codes), "invalid_label_source_candidates")
        spans = sorted(span for code in codes for span in review_spans(by_section[code], text))
        actual = sorted((span["review_id"], span["char_start"], span["char_end_exclusive"])
                        for span in label["review_span_candidates"])
        exact = sorted({sid for code in codes for sid in exact_text.get((code, text), ())})
        status = ("unique_review_span" if len(spans) == 1 else
                  "ambiguous_review_span" if spans else "no_exact_review_span")
        require(spans == actual and label["review_id_candidates"] == sorted({span[0] for span in spans})
                and label["exact_new_sentence_id_candidates"] == exact and label["link_status"] == status,
                "invalid_label_linkage")
        exact_count += bool(exact)
        statuses[status] += 1
        topics[TOPICS[topic]] += 1
    return {"rows": sum(statuses.values()), "link_status": dict(statuses), "topics": dict(topics),
            "with_exact_new_sentence": exact_count, "status": "legacy_unverified"}


def course_coverage(reviews, sentence_counts):
    courses = defaultdict(list)
    for row in reviews.values():
        courses[row["course_code"]].append(row)
    result = []
    for code, rows in sorted(courses.items()):
        representative = [row for row in rows if row["is_duplicate_candidate_representative"]]
        result.append({
            "course_code": code, "review_count": len(rows), "candidate_unique_review_count": len(representative),
            "sentence_count": sum(sentence_counts[row["review_id"]] for row in rows),
            "candidate_unique_sentence_count": sum(sentence_counts[row["review_id"]] for row in representative),
            "source_section_codes": sorted({row["source_lecture_code"] for row in rows}),
            "rate_raw_counts": dict(Counter(str(row["rate_raw"]) for row in rows)),
            "review_year_counts": dict(Counter(str(row["year"]) for row in rows)),
        })
    return result


def catalogue_evidence(reviews, offerings, official_courses):
    group_sizes = Counter(tuple(review[field] for field in ("term", "course_code", "section_code", "lab_code"))
                          for review in reviews.values())
    return catalogue_group_evidence(group_sizes, offerings, official_courses)


def catalogue_group_evidence(group_sizes, offerings, official_courses):
    indexed = defaultdict(list)
    terms = {row.term for row in offerings}
    known_codes = set(official_courses) | {row.course_code for row in offerings}
    by_course_term = Counter((row.term, row.course_code) for row in offerings)
    for row in offerings:
        indexed[(row.term, row.course_code, row.section, row.lab)].append(row)
    counts, by_course, reasons, groups = Counter(), defaultdict(Counter), Counter(), []
    for (term, code, section, lab), review_count in sorted(group_sizes.items()):
        candidates = indexed.get((term, code, section, lab), [])
        portal_status = None
        if term not in terms:
            state, reason = "OUT_OF_COVERAGE", "term_not_in_regular_snapshot"
        elif not code.startswith("ECO") and not candidates:
            state, reason = "OUT_OF_COVERAGE", "department_outside_loaded_scope"
        elif len({row.id for row in candidates}) != len(candidates):
            state, reason = "CONFLICT", "conflicting_snapshot_versions"
        elif len(candidates) > 1:
            state, reason = "MULTIPLE_CANDIDATES", "multiple_catalogue_sections"
        elif candidates:
            if candidates[0].open:
                portal_status = "open"
                state, reason = "SECTION_CANDIDATE", "same_term_and_section_code"
            else:
                portal_status = "cancelled"
                state, reason = "CANCELLED_SECTION_CANDIDATE", "section_marked_closed"
        elif code in known_codes:
            state, reason = "VERIFIED_COURSE", "official_code_without_section_match"
        else:
            state, reason = "UNMATCHED", "official_code_not_verified"
        groups.append({"term": term, "course_code": code, "section": section, "lab": lab, "status": state,
                       "portal_status": portal_status, "reason": reason, "course_verified": code in known_codes,
                       "confidence": "candidate_only" if candidates else "course_identity_only" if
                       code in known_codes else "unverified",
                       "candidate_count": len(candidates), "course_term_count": by_course_term[(term, code)],
                       "candidate_campuses": sorted({row.campus for row in candidates}), "review_count": review_count})
        counts[state] += review_count
        reasons[reason] += review_count
        by_course[code][state] += review_count
    return {"counts": dict(counts), "by_course": dict(by_course), "reasons": dict(reasons),
            "course_verified_reviews": sum(group["review_count"] for group in groups if group["course_verified"]),
            "portal_divisions": len({row.id for row in offerings}), "portal_terms": sorted(terms),
            "groups": groups}


def audit(directory, offerings, official_courses=()):
    files = manifest(directory)
    with (directory / "audit_summary.json").open(encoding="utf-8-sig") as source:
        reported = json.load(source, object_pairs_hook=unique_object)
    tokens = {name: Counter() for name in ("reviews", "sentences", "labels")}
    reviews, within, cross = read_reviews(directory / "reviews.jsonl", tokens["reviews"])
    sentences, exact_text = read_sentences(directory / "sentences.jsonl", reviews, tokens["sentences"])
    labels = read_labels(directory / "training_labels.jsonl", reviews, exact_text, tokens["labels"])

    coverage = course_coverage(reviews, sentences)
    eco = [course for course in coverage if course["course_code"].startswith("ECO")]
    all_codes = {row["source_lecture_code"] for row in reviews.values()}
    cross_groups = [records for records in cross.values()
                    if len({row["source_lecture_code"] for row in records}) > 1]
    counts = {
        "reviews": len(reviews), "candidate_unique_reviews": len(within), "cross_scope_candidate_representatives": len(cross),
        "sentences": sum(sentences.values()),
        "candidate_unique_sentences": sum(course["candidate_unique_sentence_count"] for course in coverage),
        "reviews_with_verified_span_coverage": len(reviews),
        "eco_reviews": sum(course["review_count"] for course in eco),
        "eco_candidate_unique_reviews": sum(course["candidate_unique_review_count"] for course in eco),
        "eco_sentences": sum(course["sentence_count"] for course in eco),
        "eco_candidate_unique_sentences": sum(course["candidate_unique_sentence_count"] for course in eco),
    }
    group_counts = {
        "unique_source_section_codes": len(all_codes), "unique_course_codes": len(coverage),
        "eco_source_section_codes": sum(code.startswith("ECO") for code in all_codes),
        "eco_course_codes": len(eco), "exact_duplicate_candidate_excess": len(reviews) - len(within),
        "duplicate_candidate_groups_with_multiple_records": sum(len(group) > 1 for group in within.values()),
        "cross_section_candidate_groups": len(cross_groups),
        "cross_section_candidate_rows": sum(map(len, cross_groups)),
        "eco_cross_section_candidate_groups": sum(group[0]["course_code"].startswith("ECO") for group in cross_groups),
    }
    actual = {
        **counts, **group_counts,
        **{f"labels.{key}": labels[key] for key in ("rows", "link_status")},
        "raw_years": dict(Counter(str(row["year"]) for row in reviews.values())),
        "raw_semesters": dict(Counter(row["semester_raw"] for row in reviews.values())),
        "raw_rates": dict(Counter(str(row["rate_raw"]) for row in reviews.values())),
    }
    expected = {**reported, **reported["counts"],
                **{f"labels.{key}": reported["labels"][key] for key in ("rows", "link_status")}}
    differences = sorted(key for key in actual.keys() & expected.keys() if actual[key] != expected[key])
    with (directory / "course_coverage.json").open(encoding="utf-8-sig") as source:
        expected_coverage = json.load(source, object_pairs_hook=unique_object)
    require(isinstance(expected_coverage, list), "invalid_course_coverage")
    expected_by_code = {row["course_code"]: row for row in expected_coverage}
    require(len(expected_by_code) == len(expected_coverage), "duplicate_course_coverage")
    actual_by_code = {row["course_code"]: row for row in coverage}
    differing_courses = sorted(code for code in actual_by_code.keys() | expected_by_code.keys()
                               if actual_by_code.get(code) != expected_by_code.get(code))
    original_names = ("raw.json", "processed.json", "train_dataset.csv")
    originals = {name: (directory / "original" / name).is_file() for name in original_names}
    require(reported["version"] == "1.0.0", "unsupported_archive_version")
    digest_inputs = [files[name]["sha256"] for name in ("reviews.jsonl", "sentences.jsonl", "training_labels.jsonl")]
    return {
        "version": reported["version"], "checksum": stable(digest_inputs), "files": files, "originals": originals,
        "counts": counts, "groups": group_counts, "coverage": coverage, "labels": labels,
        "by_term": dict(Counter(row["term"] for row in reviews.values())),
        "years": actual["raw_years"], "rates": actual["raw_rates"], "semesters": actual["raw_semesters"],
        "protected_tokens": tokens, "pii_pattern_review_count": sum(bool(PII.search(row["content_raw"]))
                                                                 for row in reviews.values()),
        "summary_differences": differences, "coverage_differences": differing_courses,
        "reported_old_sentence_count": int(reported["old_processed"]["sentences"]),
        "mapping": catalogue_evidence(reviews, offerings, official_courses),
    }
