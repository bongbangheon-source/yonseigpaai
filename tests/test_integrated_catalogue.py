import pytest
from fastapi.testclient import TestClient

from apps.api.catalogue_routes import section_details
from apps.api.main import app
from apps.api.student_store import StudentStore
from scripts.integrate_yonsei_catalogue import read_dictionary, render_projection


def test_schedule_keeps_period_gaps_and_async_reservations():
    row = {"instructors": "교수 가·교수 나", "meetings": [{"day": "월", "periods": [1, 2, 4]},
                                                      {"raw": "시간미정", "status": "unresolved"}], "delivery": None}
    result = section_details(row)
    assert result["instructor_state"] == "multiple_listed"
    assert result["schedule_state"] == "partially_unparsed"
    assert [(item["starts_at"], item["ends_at"]) for item in result["meeting_blocks"]] == [
        ("09:00", "10:50"), ("12:00", "12:50"),
    ]
    async_result = section_details({**row, "delivery": "동영상콘텐츠"})
    assert async_result["schedule_state"] == "online_video"
    assert all(block["starts_at"] is None for block in async_result["meeting_blocks"])


def test_course_lists_are_filtered_and_detail_preserves_unknown_review_rights():
    sample = {"course_code": "ECO1003", "level": 1}

    class CatalogueStore:
        def request(self, method, path, *, data):
            assert (method, path) == ("POST", "/rest/v1/rpc/query_yonsei_catalogue")
            assert data["page_size"] <= 200
            if data["search_text"]:
                assert data["instructor"] == "Synthetic"
                assert data["academic_term"] == "2026-2"
            return {"items": [sample] if data["view_name"] == "courses" else []}

    app.dependency_overrides[StudentStore] = CatalogueStore
    try:
        with TestClient(app) as client:
            found = client.get("/v1/catalog/courses?q=ECO1003&term=2026-2&professor=Synthetic")
            assert found.json()["data"]["items"] == [sample]
            detail = client.get("/v1/catalog/courses/ECO1003?cohort=2026")
            assert detail.json()["data"]["reviews"] == {"state": "not_available", "score": None}
            assert detail.json()["data"]["requirement_preview"]["state"] == "unknown"
            assert client.get("/v1/catalog/sections?limit=201").status_code == 422
    finally:
        app.dependency_overrides.pop(StudentStore, None)


def test_importer_deduplicates_exact_course_names_and_rejects_conflicting_data(tmp_path):
    path = tmp_path / "dictionary.csv"
    header = "학정번호,국문과목명,영문과목명\n"
    row = "ECO1003,테스트,Test\n"
    path.write_text(header + row * 2, encoding="utf-8")
    dictionary = read_dictionary(path)
    assert len(dictionary["courses"]) == 1
    assert "Test" not in render_projection(590, dictionary, [])
    path.write_text(header + row + "ECO1003,테스트2,Test 2\n", encoding="utf-8")
    with pytest.raises(ValueError, match="unresolved_official_course_dictionary"):
        read_dictionary(path)
