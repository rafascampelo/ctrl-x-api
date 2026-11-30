from datetime import UTC, datetime, timedelta
from math import ceil
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    COOKIE_NAME,
    SESSION_DURATION_SECONDS,
    SESSION_REMAINING_HEADER,
    cookie_auth,
    current_user,
    require_trusted_origin,
)
from app.db.session import get_db
from app.models.auth import AuthSession
from app.models.user import User
from app.repositories.auth import audit, reserve_request_attempt
from app.schemas.auth import (
    Credentials,
    ErrorResponse,
    Registration,
    RegistrationAcknowledgement,
    UserResponse,
)
from app.services import auth

router = APIRouter(prefix="/auth", tags=["auth"], responses={
    422: {"model": ErrorResponse, "description": "Invalid request payload"},
})
REFRESH_COOKIE = "ctrlx_refresh"


def _cookie_samesite() -> str:
    return "lax" if get_settings().app_env == "development" else "none"


def _set_access_cookie(response: Response, token: str, seconds: int) -> None:
    response.set_cookie(
        COOKIE_NAME, token, max_age=seconds, httponly=True,
        secure=get_settings().app_env != "development", samesite=_cookie_samesite(), path="/",
    )


def _set_session_remaining(response: Response, expires_at: datetime) -> int:
    seconds = max(0, ceil((expires_at - datetime.now(UTC)).total_seconds()))
    response.headers["Cache-Control"] = "no-store"
    response.headers[SESSION_REMAINING_HEADER] = str(seconds)
    return seconds


@router.post("/register", response_model=RegistrationAcknowledgement, status_code=202,
             dependencies=[Depends(require_trusted_origin)], responses={
                 403: {"model": ErrorResponse, "description": "Missing or untrusted Origin"},
             })
def register(data: Registration, db: Annotated[Session, Depends(get_db)]):
    retry_after = reserve_request_attempt(db, "register", data.email, 5, 3600)
    if retry_after:
        raise HTTPException(429, "Too many registration attempts",
                            headers={"Retry-After": str(retry_after)})
    auth.register(db, data)
    return RegistrationAcknowledgement(
        detail="If the email can be registered, sign in with the submitted credentials."
    )


@router.post("/login", response_model=UserResponse, dependencies=[Depends(require_trusted_origin)],
             responses={
                 200: {"description": "User and host-only ctrlx_access JWT cookie. "
                       f"HttpOnly; Path=/; Max-Age={SESSION_DURATION_SECONDS}; SameSite=None. "
                       "Secure outside development. Rotating refresh cookie is also issued.",
                       "headers": {"Set-Cookie": {"schema": {"type": "string"}},
                                   "Cache-Control": {"schema": {"type": "string"}},
                                   SESSION_REMAINING_HEADER: {"schema": {"type": "integer"}}}},
                 401: {"model": ErrorResponse, "description": "Invalid credentials"},
                 403: {"model": ErrorResponse, "description": "Missing or untrusted Origin"},
                 429: {"model": ErrorResponse, "description": "Login limit reached", "headers": {
                     "Retry-After": {"schema": {"type": "integer"}}}},
             })
def login(data: Credentials, response: Response, db: Annotated[Session, Depends(get_db)]):
    user = auth.authenticate(db, data)
    access, refresh = auth.start_session(db, user)
    _set_access_cookie(response, access, SESSION_DURATION_SECONDS)
    response.set_cookie(REFRESH_COOKIE, refresh, max_age=get_settings().refresh_days * 86400,
                        httponly=True, secure=get_settings().app_env != "development",
                        samesite=_cookie_samesite(), path="/api/v1/auth")
    response.headers["Cache-Control"] = "no-store"
    response.headers[SESSION_REMAINING_HEADER] = str(SESSION_DURATION_SECONDS)
    return user


@router.get("/me", response_model=UserResponse,
            responses={
                200: {"headers": {SESSION_REMAINING_HEADER: {"schema": {"type": "integer"}}}},
                401: {"model": ErrorResponse, "description": "Missing, expired, invalid or revoked session"},
            })
def me(request: Request, response: Response, user: Annotated[User, Depends(current_user)],
       db: Annotated[Session, Depends(get_db)]):
    audit(db, "session_viewed", user.id)
    db.commit()
    _set_session_remaining(response, request.state.auth_session_expires_at)
    return user


@router.post("/refresh", status_code=204, responses={
    204: {"headers": {
        "Set-Cookie": {"schema": {"type": "string"}},
        SESSION_REMAINING_HEADER: {"schema": {"type": "integer"}},
    }},
    401: {"model": ErrorResponse, "description": "Missing, expired, invalid or revoked session"},
    403: {"model": ErrorResponse, "description": "Missing or untrusted Origin"},
})
def refresh(request: Request, db: Annotated[Session, Depends(get_db)],
            _origin: Annotated[None, Depends(require_trusted_origin)]):
    token, refresh_token, expires_at = auth.rotate_refresh(
        db, request.cookies.get(REFRESH_COOKIE, ""),
    )
    response = Response(status_code=204)
    _set_session_remaining(response, datetime.now(UTC) + timedelta(seconds=SESSION_DURATION_SECONDS))
    _set_access_cookie(response, token, SESSION_DURATION_SECONDS)
    response.set_cookie(REFRESH_COOKIE, refresh_token,
                        max_age=max(0, ceil((expires_at - datetime.now(UTC)).total_seconds())),
                        httponly=True, secure=get_settings().app_env != "development",
                        samesite=_cookie_samesite(), path="/api/v1/auth")
    return response


@router.post("/logout", status_code=204,
             dependencies=[Depends(require_trusted_origin), Depends(cookie_auth)],
             openapi_extra={"security": [{"APIKeyCookie": []}, {}]},
             responses={
                 204: {"description": "Session revoked and ctrlx_access cookie removed",
                       "headers": {"Set-Cookie": {"schema": {"type": "string"}}}},
                 403: {"model": ErrorResponse, "description": "Missing or untrusted Origin"},
             })
def logout(request: Request, db: Annotated[Session, Depends(get_db)]):
    refresh_credential = request.cookies.get(REFRESH_COOKIE, "")
    revoked_by_refresh = auth.revoke_refresh(db, refresh_credential) if refresh_credential else False
    try:
        user = current_user(request, db)
    except HTTPException as error:
        if error.status_code != 401:
            raise
        if not revoked_by_refresh:
            audit(db, "logout_anonymous")
    else:
        db.execute(update(AuthSession).where(
            AuthSession.id == request.state.auth_session_id,
            AuthSession.revoked_at.is_(None),
        ).values(revoked_at=datetime.now(UTC)))
        audit(db, "logout_succeeded", user.id)
    db.commit()
    response = Response(status_code=204, headers={"Cache-Control": "no-store"})
    response.delete_cookie(COOKIE_NAME, path="/", httponly=True,
                           secure=get_settings().app_env != "development",
                           samesite=_cookie_samesite())
    response.delete_cookie(REFRESH_COOKIE, path="/api/v1/auth", httponly=True,
                           secure=get_settings().app_env != "development",
                           samesite=_cookie_samesite())
    return response
