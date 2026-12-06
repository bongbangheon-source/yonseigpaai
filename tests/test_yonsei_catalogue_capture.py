import pytest

from collectors.yonsei import mileage_capture as mileage
from collectors.yonsei.catalogue_capture import (
    SCOPE,
    normalize_course_rows,
    preserve_reviewed_fields,
)
from collectors.yonsei.live_pilot import HOST
from scripts.import_yonsei_live import mileage_snapshot, snapshots

PUBLIC_ROW = {
    "syy": "2026", "smtDivCd": "20", "campsDivNm": "신촌", "estblDeprtNm": "상경대학 경제학전공",
    "subjtnb": "ECO1001", "corseDvclsNo": "01", "prctsCorseDvclsNo": "00", "subjtNm": "합성 과목",
    "rmvlcYn": "1", "cdt": 3, "lctreTimeNm": "월1,2", "lecrmNm": "합성 강의실",
}


def test_live_snapshot_preserves_scope_and_only_versions_changed_content():
    rows = normalize_course_rows([PUBLIC_ROW, PUBLIC_ROW])
    assert len(rows) == 1
    assert rows[0]["normalized"]["status"] == "cancelled"
    capture = {"source": "yonsei_public_catalogue", "scope": SCOPE, "sections": rows,
               "source_sha256": "a" * 64, "observed_at": "2026-12-01T00:00:00+00:00"}
    first, = snapshots(capture)
    later, = snapshots({**capture, "source_sha256": "b" * 64, "observed_at": "2026-12-02T00:00:00+00:00"})
    assert first["content_sha256"] == later["content_sha256"]
    changed = normalize_course_rows([{**PUBLIC_ROW, "rmvlcYn": "0"}])
    revised, = snapshots({**capture, "sections": changed})
    assert revised["resource_key"] == first["resource_key"]
    assert revised["content_sha256"] != first["content_sha256"]
    with pytest.raises(ValueError, match="unexpected_campus"):
        normalize_course_rows([{**PUBLIC_ROW, "campsDivNm": "국제"}])


def test_history_keeps_regular_semester_identity_in_capture_and_snapshot():
    historical = {**PUBLIC_ROW, "syy": "2023", "smtDivCd": "10"}
    sections = normalize_course_rows([historical], term="2023-1")
    record, = snapshots({
        "source": "yonsei_public_catalogue", "scope": {**SCOPE, "term": "2023-1"},
        "source_sha256": "c" * 64, "observed_at": "2026-12-01T00:00:00+00:00", "sections": sections,
    })
    assert record["resource_key"] == "live:yonsei:2023-1|sinchon|ECO1001-01-00"
    assert record["payload"]["scope"]["term"] == "2023-1"
    with pytest.raises(ValueError, match="unexpected_course_scope"):
        normalize_course_rows([historical], term="2023-2")
    with pytest.raises(ValueError, match="unexpected_course_scope"):
        normalize_course_rows([{**historical, "smtDivCd": "11"}], term="2023-1")


def test_mileage_snapshot_keeps_null_quota_and_application_range_separate():
    row = {**mileage.IDENTITY, "syy": "2025", "smtDivCd": "20", "campsDivNm": "신촌",
           "atnlcPercpCnt": "27", "sy1PercpCnt": 0, "mjrprPercpCnt": "미제공", "minMlg": 1, "cnt": 42}
    values = mileage.normalize_summary(mileage.public_rows({"dsSles251": [row]}, summary=True))
    assert values["total_quota"] == 27 and values["year_1_quota"] == 0 and values["major_quota"] is None
    assert values["application_min"] == 1 and "admission_cutoff" not in values
    capture = {
        "source": mileage.SOURCE, "source_url": f"https://{HOST}{mileage.SUMMARY_PATH}",
        "source_sha256": "c" * 64, "observed_at": "2026-12-01T00:00:00+00:00",
        "scope": {"term": mileage.TERM, "campus": mileage.CAMPUS, "section": mileage.SECTION},
        "normalized": values,
    }
    first = mileage_snapshot(capture)
    assert mileage_snapshot({**capture, "source_sha256": "d" * 64})["content_sha256"] == first["content_sha256"]
    revised = mileage_snapshot({**capture, "normalized": {**values, "total_quota": 28}})
    assert revised["resource_key"] == first["resource_key"]
    assert revised["content_sha256"] != first["content_sha256"]
    with pytest.raises(ValueError, match="unexpected_public_mileage_dataset"):
        mileage.public_rows({"dsSles251": [row], "dsSles440": []}, summary=True)

def test_reviewed_raw_capture_does_not_copy_sensitive_values():
    raw = {**PUBLIC_ROW, "hy": "1,2", "atntnMattrDesc": "private@example.invalid",
           "sessionToken": "hidden-string", "cgprfNndsYn": "unexpected payload"}
    sections = normalize_course_rows([raw])
    capture = preserve_reviewed_fields([raw], sections, scope=SCOPE, observed_at="2026-01-01", body_hash="a"*64)
    assert "private@example.invalid" not in str(capture) and "hidden-string" not in str(capture)
    assert capture["rows"][0]["structured_fields"]["hy"] == {"state": "UNINTERPRETED", "value": "1,2"}
    assert capture["rows"][0]["structured_fields"]["cgprfNndsYn"] == {"state": "WITHHELD"}
    assert "atntnMattrDesc" in capture["rows"][0]["withheld_field_names"]
    assert len(capture["normalized_sha256"]) == 64
