"""Password-protected access: one shared access password checked on the server, a signed HttpOnly session cookie, and a guard on every API route.

The password never reaches the browser: the page sends what was typed, the server compares it (PBKDF2, constant-time) and answers with a cookie that
JavaScript cannot read. Change it with the environment variable APP_ACCESS_PASSWORD (the built-in default is only stored as a hash)."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
import unicodedata
from collections import defaultdict

from fastapi import APIRouter, Body, Request, Response
from fastapi.responses import JSONResponse

COOKIE = "hrpath_session"
SESSION_SECONDS = 8 * 3600
_SALT = b"hrpath-ai-access-v1"
_ITER = 200_000
# PBKDF2-SHA256 of the default access password (the clear text is not kept in the code)
_DEFAULT_HASH = "709f3525ea7d0da850ce07b71e5cb2bf31d688e2419bebebe8e4a313667fe653"

# API paths reachable without a session: health check, the login itself, and the builder's error channel.
OPEN_PREFIXES = ("/api/health", "/api/auth/", "/api/__app_errors")

router = APIRouter(prefix="/api/auth", tags=["auth"])


_INVISIBLE = dict.fromkeys([0x200B, 0x200C, 0x200D, 0x2060, 0xFEFF, 0x00A0], None)


def normalize(password: str) -> str:
    """What was typed, cleaned of what a keyboard or a copy-paste adds by accident: surrounding spaces, no-break spaces and
    zero-width characters, and composed/decomposed accents (NFC). Letters, case and symbols such as @ are kept exactly."""
    return unicodedata.normalize("NFC", password.translate(_INVISIBLE)).strip()


def _derive(password: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", normalize(password).encode("utf-8"), _SALT, _ITER).hex()


def _expected_hash() -> str:
    env = os.environ.get("APP_ACCESS_PASSWORD", "")
    return _derive(env) if env else _DEFAULT_HASH


def _secret() -> bytes:
    explicit = os.environ.get("APP_SESSION_SECRET", "")
    if explicit:
        return explicit.encode()
    # stable across restarts without extra configuration: derived from the app's own key and the password hash
    base = os.environ.get("UT_API_KEY", "") + _expected_hash()
    return hashlib.sha256(("session:" + base).encode()).digest() if base else _RANDOM


_RANDOM = secrets.token_bytes(32)


def make_token(now: float | None = None) -> str:
    payload = base64.urlsafe_b64encode(json.dumps({"exp": int((now or time.time()) + SESSION_SECONDS)}).encode()).decode().rstrip("=")
    sig = hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def valid_token(token: str | None, now: float | None = None) -> bool:
    if not token or "." not in token:
        return False
    payload, sig = token.rsplit(".", 1)
    if not hmac.compare_digest(sig, hmac.new(_secret(), payload.encode(), hashlib.sha256).hexdigest()):
        return False
    try:
        exp = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))["exp"]
    except (ValueError, KeyError, TypeError):
        return False
    return (now or time.time()) < exp


# ── Brute-force brake: 5 wrong passwords from one address, then one minute of refusals ──
_fails: dict[str, list[float]] = defaultdict(list)
MAX_FAILS, WINDOW = 5, 60


def _client(request: Request) -> str:
    fwd = request.headers.get("x-forwarded-for", "")
    return (fwd.split(",")[0].strip() or (request.client.host if request.client else "?"))


def _blocked(who: str, now: float) -> bool:
    _fails[who] = [t for t in _fails[who] if now - t < WINDOW]
    return len(_fails[who]) >= MAX_FAILS


def _secure(request: Request) -> bool:
    return request.headers.get("x-forwarded-proto", request.url.scheme) == "https"


@router.post("/login")
async def login(request: Request, response: Response, payload: dict = Body(...)):
    who, now = _client(request), time.time()
    if _blocked(who, now):
        return {"authenticated": False, "detail": "Trop de tentatives. Patientez une minute avant de réessayer."}
    typed = payload.get("password")
    ok = isinstance(typed, str) and 0 < len(typed) <= 200 and normalize(typed) != "" and hmac.compare_digest(_derive(typed), _expected_hash())
    if not ok:
        _fails[who].append(now)
        # Answered with 200 and `authenticated: false`: a wrong password is a normal outcome of the form, not a failure of the app
        # (an HTTP 4xx would be reported to the error log as a runtime error).
        return {"authenticated": False, "detail": "Mot de passe incorrect."}
    _fails.pop(who, None)
    response.set_cookie(COOKIE, make_token(now), max_age=SESSION_SECONDS, httponly=True, samesite="lax", secure=_secure(request), path="/")
    return {"authenticated": True}


@router.post("/logout")
async def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    return {"authenticated": False}


@router.get("/me")
async def me(request: Request):
    return {"authenticated": valid_token(request.cookies.get(COOKIE))}


def install(app) -> None:
    """Every API route needs a valid session cookie, except the open prefixes (and CORS preflights)."""
    app.include_router(router)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api") and request.method != "OPTIONS" and not path.startswith(OPEN_PREFIXES):
            if not valid_token(request.cookies.get(COOKIE)):
                return JSONResponse({"detail": "Accès protégé : connectez-vous."}, status_code=401)
        return await call_next(request)
