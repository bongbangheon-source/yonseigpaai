import json
import re
from collections import Counter
from zipfile import ZipFile

import pytest

from collectors.common.course_matching import Offering
from collectors.everytime.ybigta_archive import (
    catalogue_evidence,
    read_reviews,
    read_sentences,
    stable,
)
from scripts.import_ybigta_archive import extract_archive, render_metadata_sql


def write_jsonl(path, rows):
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")


def test_protects_grade_range_and_offsets(tmp_path):
    rid = "0" * 24
    raw = "A+는 1~3회.\n과제가 없음."
    row = {
        "review_id": rid, "source_row_index": 0, "source": "YBIGTA_archive_2024",
        "source_lecture_code": "ECO1103-01-00", "course_code": "ECO1103", "section_code": "01", "lab_code": "00",
        "year": 2023, "semester_raw": "1학기", "term": "2023-1", "rate_raw": 80, "rating_5_inferred": 4,
        "alternate_code_raw": None, "instructor": None, "campus": None,
        "content_raw": raw, "content_clean": raw.replace("\n", " "),
        "duplicate_candidate_group": stable(["ECO1103-01-00", 2023, "1학기", 80, raw]),
        "duplicate_candidate_count": 1, "is_duplicate_candidate_representative": True,
        "cross_section_candidate_group": stable(["ECO1103", 2023, "1학기", 80, raw]),
        "cross_section_candidate_codes": ["ECO1103-01-00"], "cross_section_candidate_count": 1,
    }
    source = tmp_path / "reviews.jsonl"
    write_jsonl(source, [row])
    tokens = Counter()
    reviews, _, _ = read_reviews(source, tokens)
    assert tokens["grade"] == tokens["range"] == tokens["negation"] == 1
    sentence_file = tmp_path / "sentences.jsonl"
    sentence = {**row, "sentence_id": f"{rid}:0000", "sentence_index": 0, "char_start": 0,
                "char_end_exclusive": len(raw), "segmentation_method": "conservative_punctuation_v1"}
    write_jsonl(sentence_file, [sentence])
    assert read_sentences(sentence_file, reviews, Counter())[0][rid] == 1
    write_jsonl(sentence_file, [{**sentence, "char_start": 1}])
    with pytest.raises(ValueError, match="invalid_sentence_span"):
        read_sentences(sentence_file, reviews, Counter())
    write_jsonl(source, [{**row, "content_clean": row["content_clean"].replace("A+", "A")}])
    with pytest.raises(ValueError, match="invalid_text_normalization"):
        read_reviews(source, Counter())


def test_never_promotes_repeated_section_code_or_historical_alias():
    def offering(identity, campus, *, open=True):
        return Offering(id=identity, university="YONSEI", course_code="ECO1103", term="2023-1",
                        section="01", lab="00", campus=campus, title="미시경제원론", open=open)

    archived = {"term": "2023-1", "course_code": "ECO1103", "section_code": "01", "lab_code": "00"}
    reviewed = {"current": archived, "historical": {**archived, "term": "2022-2"},
                "old_code": {**archived, "course_code": "ECO1001"}}
    live = [offering("a", "sinchon"), offering("b", "international")]
    summary = catalogue_evidence(reviewed, live, [])
    assert summary["counts"] == {"MULTIPLE_CANDIDATES": 1, "OUT_OF_COVERAGE": 1, "UNMATCHED": 1}
    assert catalogue_evidence({"r": archived}, live[:1], [])["counts"] == {"SECTION_CANDIDATE": 1}
    closed = offering("a", "sinchon", open=False)
    result = catalogue_evidence({"r": archived}, [closed], [])
    assert result["counts"] == {"CANCELLED_SECTION_CANDIDATE": 1}
    assert result["groups"][0]["portal_status"] == "cancelled"
    assert result["groups"][0]["confidence"] == "candidate_only"
    assert catalogue_evidence({"r": archived}, [closed, live[1]], [])["counts"] == {
        "MULTIPLE_CANDIDATES": 1,
    }
    assert catalogue_evidence({"r": archived}, [closed, live[0]], [])["counts"] == {"CONFLICT": 1}


def test_rejects_zip_path_traversal(tmp_path):
    archive = tmp_path / "archive.zip"
    with ZipFile(archive, "w") as zipped:
        zipped.writestr("../outside.jsonl", "fixture")
    with pytest.raises(ValueError, match="unsafe_archive_member"):
        extract_archive(archive, tmp_path / "extract")
    assert not (tmp_path / "outside.jsonl").exists()


def test_persistent_sql_contains_only_aggregate_projection():
    report = {
        "version": "1.0.0", "checksum": "a" * 64, "counts": {"reviews": 1}, "groups": {}, "files": {},
        "by_term": {}, "rates": {}, "coverage": [], "labels": {"status": "legacy_unverified"},
        "summary_differences": [], "coverage_differences": [],
        "mapping": {"counts": {}, "by_course": {}, "reasons": {}, "portal_divisions": 0, "portal_terms": [],
                    "groups": [{"raw": "private-marker"}]},
        "content_raw": "secret text", "review_id": "raw-review-identifier",
    }
    sql = render_metadata_sql(report)
    raw = bytes.fromhex(re.search(r"decode\('([a-f0-9]+)'", sql)[1])
    assert b"private-marker" not in raw and b"secret text" not in raw and b"raw-review-identifier" not in raw
    assert json.loads(raw)["storage_scope"] == "private_aggregate_audit"
    assert "on conflict (source_id, checksum, importer_version) do nothing" in sql
