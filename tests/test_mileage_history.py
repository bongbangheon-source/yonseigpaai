"""Official summary contracts and synthetic allocation edge cases."""

import json
import os

import pytest
from fastapi.testclient import TestClient

from apps.api.academic_chat import mileage_advice
from apps.api.main import app
from apps.api.mileage_history import (
    aggregate_terms,
    allocation_evidence,
    analyze_section,
    historical_metrics,
)
from apps.api.yonsei_enrollment_policy import public_mileage_rules
from collectors.yonsei import mileage_capture as capture
from collectors.yonsei.mileage_batch import load_checkpoint, save_checkpoint, state
from scripts.local_supabase import app_environment


def test_scope_bindings_null_values_and_rank_rejection(tmp_path):
    scope = {"term": "2024-1", "campus": "international", "section": "ECO1003-02-00"}
    row = {**capture.identity(scope), "syy": "2024", "smtDivCd": "10", "syySmtDivCd": "202410"}
    assert capture.public_mileage_form([row], summary=True, scope=scope)
    assert not capture.public_mileage_form([row], summary=True, scope={**scope, "term": "2024-2"})
    assert not capture.public_mileage_form([row], summary=True, scope={**scope, "section": "ECO1003-03-00"})
    result = {**row, "campsDivNm": "국제", "atnlcPercpCnt": "", "cnt": "0", "usePosblMaxMlgVal": "12"}
    assert capture.normalize_summary([result], scope)["applicants"] == 0
    assert capture.normalize_summary([result], scope)["total_quota"] is None
    with pytest.raises(ValueError, match="identity"):
        capture.normalize_summary([result], {**scope, "campus": "sinchon"})
    with pytest.raises(ValueError, match="dataset"):
        capture.public_rows({"dsSles251": [], "dsSles440": []}, summary=True)
    assert capture.public_rows({"dsSles251": []}, summary=True) == []
    assert state({"reason": "official_summary_unavailable"}) == "no_official_data"
    assert state({"reason": "empty_http_body"}) == "retryable"
    path = tmp_path / "ledger.json"
    entries = {"2024-1|international|ECO1003-02-00": {"status": "retryable"}}
    save_checkpoint(path, entries)
    assert load_checkpoint(path) == entries
    assert not path.with_suffix(".tmp").exists()


def test_history_scope_and_weighted_means():
    base = {"term": "2025-2", "campus": "sinchon", "status": "open", "section_key": "ECO1101-01-00",
            "observation": {"quota": 100, "applicants": 116, "application_mean": 11.81, "application_min": 1}}
    row = analyze_section(base)
    assert row["level"] == 1 and row["metrics"]["application_ratio"] == 1.16
    assert row["metrics"]["excess_applicants"] == 16
    assert row["cutoff"] is None and row["prediction"]["probability"] is None
    closed = analyze_section({**base, "status": "cancelled"})
    missing = analyze_section({**base, "observation": None})
    other = analyze_section({**base, "observation": {"quota": 50, "applicants": 0, "application_mean": None}})
    assert closed["level"] == missing["level"] == 0
    metrics, = aggregate_terms([row, closed, missing, other])
    assert (metrics["open_sections"], metrics["comparable_sections"]) == (3, 2)
    assert metrics["application_ratio"] == 116 / 150
    assert metrics["mean_application_mileage"] == 11.81
    assert historical_metrics(quota=0, applicants=30)["application_ratio"] is None
    assert historical_metrics(quota=10, applicants=20, admitted=7, registered=9)["historical_selection_rate"] == .35
    assert historical_metrics(quota=10, applicants=None, registered=9)["enrollment_utilization"] == .9


def test_synthetic_allocation_group_ties_and_partial_distributions():
    bins = [(1, 10, 0), (12, 20, 5)]
    assert allocation_evidence(bins=bins)["cutoff"] is None
    result = allocation_evidence(bins=bins, complete_distribution=True, applicants=30, admitted=5)
    assert (result["cutoff"], result["cutoff_type"], result["level"]) == (12, "TIE_DEPENDENT", 3)
    assert result["rates"][1]["historical_rate"] == .25
    other = allocation_evidence(official_cutoff=8, group="major")
    assert (other["cutoff"], other["cutoff_type"], other["level"]) == (8, "GROUP_SPECIFIC_CUTOFF", 2)
    interval = allocation_evidence(cutoff_interval=(8, 10))
    assert interval["cutoff"] is None and interval["cutoff_type"] == "INTERVAL_ONLY"
    assert allocation_evidence(bins=[(5, 9, 4)])["rates"] == []
    with pytest.raises(ValueError, match="totals"):
        allocation_evidence(bins=bins, complete_distribution=True, admitted=4)


def test_rules_by_term_and_unauthenticated_projection():
    with TestClient(app) as client:
        result = client.get("/v1/catalog/mileage/rules?term=2026-1&college=commerce_economics&progression_year=3")
        assert result.status_code == 200
        rules = result.json()["data"]
    assert rules["budget"] == 72 and rules["general_maximum"] == 36
    assert rules["tie_break_order"][:3] == ["mileage", "special_education", "major_priority"]
    assert rules["tie_break_order"][-1] == "official_random_draw"
    assert public_mileage_rules("2026-2", "sinchon", "commerce_economics", 1)["budget"] is None
    assert public_mileage_rules("2024-2", "sinchon", "commerce_economics", 3)["status"] == "unknown"


def test_chat_preserves_unknown_success_probability():
    class Store:
        def request(self, _method, path, **_options):
            if path.endswith("query_yonsei_catalogue"):
                return {"items": [{"name_ko": "경제수학(1)", "course_code": "ECO1101"}]}
            return [{"term": "2025-2", "campus": "sinchon", "status": "open", "section_key": "ECO1101-01-00",
                     "observation": {"quota": 100, "applicants": 116, "application_mean": 11.81}}]

    result = mileage_advice("2025-2 경제수학 1 평균 신청 마일리지", Store())
    assert "1.16" in result["answer"] and "11.81" in result["answer"]
    assert "선발 하한" in json.dumps(result, ensure_ascii=False)
    assert result["result"]["items"][0]["prediction"]["probability"] is None


@pytest.mark.skipif(not os.getenv("ACADEMIC_CHAT_DEV_TEST"), reason="requires local development official observations")
def test_actual_mileage_api_and_capacity_have_separate_stages(monkeypatch):
    environment = app_environment()
    for key in ("STUDENT_SUPABASE_URL", "STUDENT_SUPABASE_PUBLISHABLE_KEY"):
        monkeypatch.setenv(key, environment[key])
    with TestClient(app) as client:
        response = client.get("/v1/catalog/courses/ECO1101/mileage?term=2025-2&campus=sinchon")
        assert response.status_code == 200
        data = response.json()["data"]
        entry = next(row for row in data["items"] if row["section_key"] == "ECO1101-01-00")
        assert entry["metrics"]["application_ratio"] == 1.16
        assert entry["metrics"]["excess_applicants"] == 16
        assert entry["observation"]["application_min"] == 1
        assert entry["observation"]["application_mean"] == 11.81
        assert entry["observation"]["grade_quotas"] == [0, 61, 25, 14, 0, 0]
        assert entry["cutoff"] is entry["distribution"] is entry["prediction"]["probability"] is None
        exact = client.get(f"/v1/catalog/sections/{entry['section_id']}/mileage").json()["data"]
        assert exact == entry
        capacity = client.get("/v1/catalog/courses/ECO1103/capacity?term=2026-2").json()["data"]
        uic = next(q for row in capacity["items"] if (row["section"], row["lab"]) == ("01", "00")
                   for q in row["quota_history"]["observations"] if q["stage"] == "after_uic_first")
        assert uic["registered"] == 40 and uic.get("applicants") is None
