"""Transport Supabase student sessions through the same-origin web application."""

import os
import re

from fastapi import APIRouter, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from apps.api.student_routes import (
    Store,
    bearer_token,
    error,
    response,
)
from apps.api.student_store import StoreError

router = APIRouter(prefix="/v1")
COOKIE = "planner_refresh"
COOKIE_PATH = "/api/v1/session"
REFRESH_MAX_AGE = 7 * 24 * 60 * 60
REFRESH_TOKEN = re.compile(r"[A-Za-z0-9._~-]{8,4096}")


class RecoveryEmail(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=256, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


class Credentials(BaseModel):
    email: str = Field(min_length=3, max_length=256)
    password: SecretStr = Field(min_length=1, max_length=1024)


class Registration(RecoveryEmail):
    password: SecretStr = Field(min_length=8, max_length=1024)


class RecoveryConfirmation(RecoveryEmail):
    code: SecretStr
    password: SecretStr = Field(min_length=8, max_length=1024)


def browser_request(request):
    if request.headers.get("sec-fetch-site") not in {None, "same-origin"}:
        raise StoreError(403, "session_origin_rejected")


def cookie_options(request):
    return {
        "httponly": True,
        "samesite": "strict",
        "secure": os.getenv("APP_ENV") == "production" or request.url.scheme == "https",
        "path": COOKIE_PATH,
    }


def session_response(session, request, status=200):
    result = response({"access_token": session.get("access_token")}, status)
    renewal = session.get("refresh_token")
    if session.get("access_token") and renewal and REFRESH_TOKEN.fullmatch(renewal):
        result.set_cookie(COOKIE, renewal, max_age=REFRESH_MAX_AGE, **cookie_options(request))
    else:
        result.delete_cookie(COOKIE, **cookie_options(request))
    return result


def no_session(request):
    result = error(401, "authentication_required")
    result.delete_cookie(COOKIE, **cookie_options(request))
    return result


@router.post("/session")
def sign_in(credentials: Credentials, request: Request, store: Store):
    browser_request(request)
    try:
        session = store.request(
            "POST", "/auth/v1/token?grant_type=password",
            data={"email": credentials.email, "password": credentials.password.get_secret_value()},
        )
    except StoreError as exc:
        if exc.code == "request_rejected":
            raise StoreError(400, "invalid_credentials") from None
        raise
    return session_response(session, request)


@router.post("/signup")
def sign_up(registration: Registration, request: Request, store: Store):
    browser_request(request)
    try:
        created = store.request(
            "POST", "/auth/v1/signup",
            data={"email": registration.email, "password": registration.password.get_secret_value()},
        )
    except StoreError as exc:
        if exc.status in {400, 401, 422}:
            raise StoreError(400, "signup_rejected") from None
        raise
    return session_response(created, request, 201)


@router.post("/session/refresh")
def refresh(request: Request, store: Store):
    browser_request(request)
    renewal = request.cookies.get(COOKIE, "")
    if not REFRESH_TOKEN.fullmatch(renewal):
        return no_session(request)
    try:
        session = store.request("POST", "/auth/v1/token?grant_type=refresh_token", data={"refresh_token": renewal})
    except StoreError as exc:
        if exc.status in {400, 401, 404, 422}:
            return no_session(request)
        raise
    return session_response(session, request)


@router.delete("/session")
def sign_out(request: Request, store: Store):
    browser_request(request)
    token = request.headers.get("authorization")
    if token:
        try:
            store.request("POST", "/auth/v1/logout?scope=local", bearer=bearer_token(token))
        except StoreError as exc:
            if exc.status != 401:
                raise
    result = response({"signed_out": True})
    result.delete_cookie(COOKIE, **cookie_options(request))
    return result


def recovery_enabled():
    return os.getenv("AUTH_PASSWORD_RECOVERY_ENABLED") == "true"


@router.get("/session/features")
def features():
    return response({"password_recovery": recovery_enabled()})


@router.post("/password/reset", status_code=202)
def recover(payload: RecoveryEmail, request: Request, store: Store):
    browser_request(request)
    if not recovery_enabled():
        raise StoreError(404, "password_recovery_unavailable")
    try:
        store.request("POST", "/auth/v1/recover", data={"email": payload.email})
    except StoreError as exc:
        if exc.status not in {400, 401, 404, 422}:
            raise
    return response({"accepted": True}, 202)


@router.post("/password/reset/confirm")
def confirm_recovery(payload: RecoveryConfirmation, request: Request, store: Store):
    browser_request(request)
    if not recovery_enabled():
        raise StoreError(404, "password_recovery_unavailable")
    code = payload.code.get_secret_value()
    if not re.fullmatch(r"[0-9]{6,10}", code):
        raise StoreError(400, "invalid_recovery_code")
    try:
        session = store.request("POST", "/auth/v1/verify",
                                data={"email": payload.email, "token": code, "type": "recovery"})
    except StoreError as exc:
        if exc.status in {400, 401, 404, 422}:
            raise StoreError(400, "invalid_recovery_code") from None
        raise
    bearer = f"Bearer {session['access_token']}"
    store.request("PUT", "/auth/v1/user", bearer=bearer, data={"password": payload.password.get_secret_value()})
    result_fields = {"password_updated": True}
    try:
        store.request("POST", "/auth/v1/logout?scope=global", bearer=bearer)
    except StoreError:
        result_fields["sessions_revoked"] = False
    result = response(result_fields)
    result.delete_cookie(COOKIE, **cookie_options(request))
    return result
