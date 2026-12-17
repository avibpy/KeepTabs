"""Browser credential and Origin handling, independent of record business logic."""

import hashlib

from fastapi import HTTPException, Request

from keeptabs.config import Settings

SESSION_COOKIE = "__Host-keeptabs-session"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def require_origin(request: Request, settings: Settings) -> None:
    if request.headers.get("origin") != settings.app_origin:
        raise HTTPException(403, "Request denied")
    if request.headers.get("sec-fetch-site") not in (None, "same-origin"):
        raise HTTPException(403, "Request denied")
