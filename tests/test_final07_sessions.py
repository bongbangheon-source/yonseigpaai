from fastapi.testclient import TestClient

from apps.api.main import app
from apps.api.student_store import StoreError, StudentStore

EMAIL = "student@example.invalid"
PASSWORD = "synthetic-password"
ACCESS = "signed.access.fixture.synthetic.value"
REFRESH = "synthetic-refresh-fixture"
ROTATED = "synthetic-rotated-fixture"


def store_fixture(monkeypatch, replies):
    observed = []

    def request(_store, method, path, *, bearer=None, data=None):
        observed.append((method, path, bearer, data))
        result = replies[(method, path)]
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setenv("STUDENT_SUPABASE_URL", "http://127.0.0.1:55321")
    monkeypatch.setenv("STUDENT_SUPABASE_PUBLISHABLE_KEY", "sb_publishable_fixture")
    monkeypatch.setattr(StudentStore, "request", request)
    return observed


def test_login_and_refresh_keep_refresh_tokens_in_http_only_cookies(monkeypatch):
    calls = store_fixture(monkeypatch, {
        ("POST", "/auth/v1/token?grant_type=password"): {"access_token": ACCESS, "refresh_token": REFRESH},
        ("POST", "/auth/v1/token?grant_type=refresh_token"): {"access_token": ACCESS, "refresh_token": ROTATED},
    })
    with TestClient(app) as client:
        login = client.post("/v1/session", json={"email": EMAIL, "password": PASSWORD})
        assert login.status_code == 200 and login.json()["data"] == {"access_token": ACCESS}
        cookie = login.headers["set-cookie"]
        assert "HttpOnly" in cookie and "SameSite=strict" in cookie and "Path=/api/v1/session" in cookie
        refreshed = client.post("/v1/session/refresh", headers={"Cookie": f"planner_refresh={REFRESH}"})
        assert refreshed.status_code == 200 and refreshed.json()["data"] == {"access_token": ACCESS}
        assert ROTATED in refreshed.headers["set-cookie"]
        assert calls[-1] == ("POST", "/auth/v1/token?grant_type=refresh_token", None, {"refresh_token": REFRESH})


def test_expired_session_clears_cookie_and_cross_site_does_not_call_auth(monkeypatch):
    calls = store_fixture(monkeypatch, {
        ("POST", "/auth/v1/token?grant_type=refresh_token"): StoreError(400, "request_rejected"),
    })
    with TestClient(app) as client:
        cookie = {"Cookie": f"planner_refresh={REFRESH}"}
        foreign = client.post("/v1/session/refresh", headers=cookie | {"Sec-Fetch-Site": "cross-site"})
        assert foreign.status_code == 403 and not calls
        failure = client.post("/v1/session/refresh", headers=cookie)
        assert failure.status_code == 401 and "Max-Age=0" in failure.headers["set-cookie"]


def test_logout_revokes_only_current_session_and_clears_cookie(monkeypatch):
    calls = store_fixture(monkeypatch, {("POST", "/auth/v1/logout?scope=local"): None})
    with TestClient(app) as client:
        logout = client.delete("/v1/session", headers={"Authorization": f"Bearer {ACCESS}"})
        assert logout.status_code == 200 and "Max-Age=0" in logout.headers["set-cookie"]
    assert calls == [("POST", "/auth/v1/logout?scope=local", f"Bearer {ACCESS}", None)]


def test_password_recovery_verifies_the_one_time_code_before_updating(monkeypatch):
    monkeypatch.setenv("AUTH_PASSWORD_RECOVERY_ENABLED", "true")
    calls = store_fixture(monkeypatch, {
        ("POST", "/auth/v1/recover"): {},
        ("POST", "/auth/v1/verify"): {"access_token": ACCESS},
        ("PUT", "/auth/v1/user"): None,
        ("POST", "/auth/v1/logout?scope=global"): None,
    })
    with TestClient(app) as client:
        requested = client.post("/v1/password/reset", json={"email": EMAIL})
        assert requested.status_code == 202
        completed = client.post("/v1/password/reset/confirm",
                                json={"email": EMAIL, "code": "123456", "password": PASSWORD})
        assert completed.status_code == 200 and completed.json()["data"] == {"password_updated": True}
        assert ACCESS not in completed.text and "Max-Age=0" in completed.headers["set-cookie"]
    assert calls[1:] == [
        ("POST", "/auth/v1/verify", None, {"type": "recovery", "email": EMAIL, "token": "123456"}),
        ("PUT", "/auth/v1/user", f"Bearer {ACCESS}", {"password": PASSWORD}),
        ("POST", "/auth/v1/logout?scope=global", f"Bearer {ACCESS}", None),
    ]
