import hashlib
import hmac
import secrets
from datetime import UTC, datetime, timedelta
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import (
    DUMMY_HASH,
    SESSION_DURATION_SECONDS,
    create_access_token,
    password_hash,
)
from app.models.auth import AuthSession, UsedRefreshToken
from app.models.user import Patient, Professional, Role, User
from app.repositories.auth import audit, reserve_login_attempt, utc
from app.repositories.users import by_email
from app.schemas.auth import Credentials, Registration


def register(db: Session, data: Registration) -> User:
    user = User(email=data.email, password_hash=password_hash.hash(data.password), role=data.role)
    profile = Patient(full_name=data.full_name) if data.role == Role.PATIENT else Professional(
        full_name=data.full_name, crefito_region=data.crefito_region, crefito_number=data.crefito_number,
    )
    profile.user = user
    try:
        db.add(profile)
        db.flush()
        audit(db, "register_succeeded", user.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        audit(db, "register_rejected")
        db.commit()
        detail = ("Unable to register with these details" if data.role == Role.PROFESSIONAL
                  else "Unable to register with this email")
        raise HTTPException(status_code=409, detail=detail) from None
    return user


def authenticate(db: Session, data: Credentials) -> User:
    retry_after = reserve_login_attempt(db, data.email)
    if retry_after:
        raise HTTPException(status_code=429, detail="Too many login attempts",
                            headers={"Retry-After": str(retry_after)})
    user = by_email(db, data.email)
    valid = password_hash.verify(data.password, user.password_hash if user else DUMMY_HASH)
    if user is None or not valid:
        audit(db, "login_failed")
        db.commit()
        raise HTTPException(status_code=401, detail="Invalid credentials")
    return user


def refresh_digest(token: str) -> str:
    return hmac.new(get_settings().secret_key.get_secret_value().encode(),
                    token.encode(), hashlib.sha256).hexdigest()


def new_refresh(session_id: str) -> str:
    return session_id + "." + secrets.token_urlsafe(32)


def start_session(db: Session, user: User) -> tuple[str, str]:
    issued_at = datetime.now(UTC).replace(microsecond=0)
    session_id = str(uuid4())
    refresh = new_refresh(session_id)
    settings = get_settings()
    session = AuthSession(
        id=session_id, user_id=user.id, refresh_hash=refresh_digest(refresh),
        refresh_expires_at=issued_at + timedelta(days=settings.refresh_days),
        refresh_idle_expires_at=issued_at + timedelta(hours=settings.refresh_idle_hours),
        expires_at=issued_at + timedelta(seconds=SESSION_DURATION_SECONDS),
    )
    db.add(session)
    token = create_access_token(user, session, issued_at, issued_at)
    audit(db, "login_succeeded", user.id)
    db.commit()
    return token, refresh


def rotate_refresh(db: Session, credential: str) -> tuple[str, str, datetime]:
    try:
        session_id, secret = credential.split(".", 1)
        from uuid import UUID
        session_id = str(UUID(session_id))
        if len(secret) < 40 or len(secret) > 100:
            raise ValueError
    except (ValueError, AttributeError):
        raise HTTPException(401, "Not authenticated") from None
    session = db.get(AuthSession, session_id, with_for_update=True, populate_existing=True)
    now = datetime.now(UTC)
    invalid = HTTPException(401, "Not authenticated")
    if (session is None or session.revoked_at is not None or session.refresh_hash is None
            or session.refresh_expires_at is None or session.refresh_idle_expires_at is None):
        raise invalid
    digest = refresh_digest(credential)
    used = db.get(UsedRefreshToken, digest)
    if used is not None and used.session_id == session.id:
        # A concurrent tab may still hold the previous cookie briefly.
        if now - utc(used.rotated_at) <= timedelta(seconds=5):
            raise HTTPException(409, "Refresh already rotated")
        session.revoked_at = now
        audit(db, "refresh_reused", session.user_id)
        db.commit()
        raise invalid
    if not hmac.compare_digest(digest, session.refresh_hash):
        raise invalid
    if now >= utc(session.refresh_expires_at) or now >= utc(session.refresh_idle_expires_at):
        session.revoked_at = now
        db.commit()
        raise invalid
    user = db.get(User, session.user_id)
    if user is None:
        raise invalid
    issued_at = now.replace(microsecond=0)
    db.add(UsedRefreshToken(token_hash=session.refresh_hash, session_id=session.id, rotated_at=now))
    refresh = new_refresh(session.id)
    session.refresh_hash = refresh_digest(refresh)
    session.refresh_idle_expires_at = min(utc(session.refresh_expires_at),
                                           now + timedelta(hours=get_settings().refresh_idle_hours))
    session.expires_at = issued_at + timedelta(seconds=SESSION_DURATION_SECONDS)
    token = create_access_token(user, session, issued_at, issued_at)
    audit(db, "session_renewed", user.id)
    db.commit()
    return token, refresh, utc(session.refresh_expires_at)


def revoke_refresh(db: Session, credential: str) -> bool:
    try:
        from uuid import UUID
        session_id = str(UUID(credential.split(".", 1)[0]))
    except (ValueError, AttributeError):
        return False
    session = db.get(AuthSession, session_id, with_for_update=True, populate_existing=True)
    if session is None or session.revoked_at is not None:
        return False
    if not hmac.compare_digest(refresh_digest(credential), session.refresh_hash or ""):
        return False
    session.revoked_at = datetime.now(UTC)
    audit(db, "logout_succeeded", session.user_id)
    db.commit()
    return True
