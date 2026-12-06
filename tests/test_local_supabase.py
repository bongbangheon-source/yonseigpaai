import json

import pytest

from scripts import local_supabase as local


def test_local_cli_rejects_development_reset_and_remote_overrides(tmp_path, monkeypatch):
    development = tmp_path / "development"
    monkeypatch.setattr(local, "DEV_DIR", development)
    project = development / "supabase"
    project.mkdir(parents=True)
    (project / "config.jsonc").write_text(json.dumps({"project_id": local.DEV_ID, "experimental": {"stack": False}}))
    with pytest.raises(ValueError, match="test stack"):
        local.cli(development, local.DEV_ID, "db", "reset")
    with pytest.raises(ValueError, match="selected local stack"):
        local.cli(development, local.DEV_ID, "migration", "up", "--remote=other")
    with pytest.raises(ValueError, match="different Supabase workdir"):
        local.cli(development, local.TEST_ID, "test", "db")


def test_connect_saves_original_and_keeps_unrelated_environment(tmp_path, monkeypatch):
    class RespondingApi:
        key = "sb_" + "publishable_" + "synthetic"

        def __init__(self, settings):
            assert settings == {"API_URL": "http://127.0.0.1:55321"}

        def request(self, method, path, expected):
            assert method == "GET" and path.startswith("/")
            assert expected

    monkeypatch.setattr(local, "LocalApi", RespondingApi)
    path = tmp_path / ".env"
    original = (
        b"\xef\xbb\xbf# local\r\nSOURCE_DATA_DIR=../source_data\r\nDATABASE_URL=fake\r\n"
        b"STUDENT_API_ORIGIN=http://127.0.0.1:8000\r\nSTUDENT_SUPABASE_URL=old\r\n"
        b"STUDENT_SUPABASE_PUBLISHABLE_KEY=old\r\n"
    )
    path.write_bytes(original)
    settings = {"API_URL": "http://127.0.0.1:55321"}
    local.connect(path, settings)
    updated = path.read_bytes()
    assert updated.startswith(original[:original.index(b"STUDENT_SUPABASE_URL")])
    assert local.configured_values(path)["STUDENT_SUPABASE_PUBLISHABLE_KEY"] == RespondingApi.key
    assert path.with_name(".env.01-final-before-development").read_bytes() == original
    local.connect(path, settings)
    assert path.read_bytes() == updated
