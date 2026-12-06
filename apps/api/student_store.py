"""Supabase Data API calls and the server-only roadmap write boundary."""

import json
import os
from contextlib import contextmanager
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import urlsplit


class StoreError(Exception):
    def __init__(self, status: int, code: str):
        self.status = status
        self.code = code


class StudentStore:
    def __init__(self):
        url = urlsplit(os.getenv("STUDENT_SUPABASE_URL", ""))
        key = os.getenv("STUDENT_SUPABASE_PUBLISHABLE_KEY", "")
        local = url.hostname in {"127.0.0.1", "::1", "localhost"}
        if (not url.hostname or url.scheme not in ({"http", "https"} if local else {"https"})
                or url.username or url.password or url.query or url.fragment
                or url.path not in {"", "/"} or not key.startswith("sb_publishable_")):
            raise StoreError(503, "student_store_unconfigured")
        self.url = url
        self.key = key

    def request(self, method, path, *, bearer=None, data=None):
        return self._request(method, path, self.key, bearer=bearer, data=data)

    def roadmap_write(self, action, data):
        path = {
            "save": "/rest/v1/rpc/save_validated_student_roadmap",
            "activate": "/rest/v1/rpc/activate_validated_student_roadmap",
        }[action]
        key = os.getenv("STUDENT_ROADMAP_SERVICE_KEY", "")
        if not key.startswith(("sb_secret_", "eyJ")):
            raise StoreError(503, "roadmap_server_write_unconfigured")
        bearer = f"Bearer {key}" if key.startswith("eyJ") else None
        return self._request("POST", path, key, bearer=bearer, data=data)

    def _request(self, method, path, key, *, bearer=None, data=None):
        with self._exchange(method, path, key, bearer=bearer, data=data) as response:
            raw = response.read(16 * 1024 * 1024 + 1)
            if len(raw) > 16 * 1024 * 1024:
                raise StoreError(502, "store_response_too_large")
            payload = json.loads(raw) if raw else None
            if response.status >= 300:
                self.fail(response.status, payload)
            return payload

    def read_staged_import(self, object_key, bearer, max_bytes):
        path = f"/storage/v1/object/authenticated/student-imports/{object_key}"
        with self._exchange("GET", path, self.key, bearer=bearer) as response:
            if response.status in {400, 404}:
                raise StoreError(404, "record_not_found")
            if response.status != 200:
                self.fail(response.status, None)
            content = response.read(max_bytes + 1)
            if len(content) > max_bytes:
                raise StoreError(413, "file_too_large")
            media = response.getheader("Content-Type", "").partition(";")[0].strip().lower()
            return content, media

    @contextmanager
    def _exchange(self, method, path, key, *, bearer, data=None):
        headers = {"apikey": key, "Accept": "application/json", "Prefer": "return=representation"}
        if bearer:
            headers["Authorization"] = bearer
        content = None
        if data is not None:
            headers["Content-Type"] = "application/json"
            content = json.dumps(data, ensure_ascii=True).encode()
        connection_type = HTTPSConnection if self.url.scheme == "https" else HTTPConnection
        connection = connection_type(self.url.hostname, self.url.port, timeout=15)
        try:
            connection.request(method, path, body=content, headers=headers)
            with connection.getresponse() as response:
                yield response
        except (HTTPException, OSError, UnicodeError, ValueError):
            raise StoreError(502, "student_store_unavailable") from None
        finally:
            connection.close()

    @staticmethod
    def fail(status, payload):
        code = payload.get("code") if isinstance(payload, dict) else None
        if status in {401, 403}:
            raise StoreError(401, "authentication_required")
        if status == 404 or code == "P0002":
            raise StoreError(404, "record_not_found")
        if code in {"22023", "22P02", "23514"}:
            raise StoreError(422, "invalid_record_or_expired_review")
        if status == 409 or code == "PT409":
            raise StoreError(409, "roadmap_validation_evidence_changed")
        if status == 429:
            raise StoreError(429, "rate_limited")
        if status in {400, 422}:
            raise StoreError(400, "request_rejected")
        raise StoreError(502, "student_store_unavailable")
