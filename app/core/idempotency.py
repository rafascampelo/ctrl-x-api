"""Database-backed, transaction-bound replay records for authenticated creates."""

import base64
import hashlib
import hmac
import json
import re
from datetime import UTC, datetime, timedelta

from cryptography.fernet import Fernet
from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.idempotency import IdempotencyRecord
from app.repositories.auth import utc

TTL = timedelta(hours=24)


def _fernet():
    secret = get_settings().secret_key.get_secret_value().encode()
    key = base64.urlsafe_b64encode(hashlib.sha256(b"idempotency-response\0" + secret).digest())
    return Fernet(key)


def fingerprint(value) -> str:
    encoded = json.dumps(jsonable_encoder(value), sort_keys=True, separators=(",", ":"),
                         ensure_ascii=False).encode()
    return hashlib.sha256(encoded).hexdigest()


def begin(db: Session, user_id: str, operation: str, key: str | None, payload):
    if key is None:
        return None, None
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,128}", key):
        raise HTTPException(422, "Invalid Idempotency-Key")
    secret = get_settings().secret_key.get_secret_value().encode()
    key_hash = hmac.new(secret, f"{user_id}\0{operation}\0{key}".encode(), hashlib.sha256).hexdigest()
    request_hash = fingerprint(payload)
    now = datetime.now(UTC).replace(microsecond=0)
    values = {"key_hash": key_hash, "request_hash": request_hash,
              "response_ciphertext": None, "created_at": now, "expires_at": now + TTL}
    if db.get_bind().dialect.name == "mysql":
        statement = mysql_insert(IdempotencyRecord).values(**values)
        statement = statement.on_duplicate_key_update(key_hash=statement.inserted.key_hash)
    else:
        statement = sqlite_insert(IdempotencyRecord).values(**values).on_conflict_do_nothing()
    db.execute(statement)
    record = db.scalar(select(IdempotencyRecord).where(IdempotencyRecord.key_hash == key_hash)
                       .with_for_update())
    if utc(record.expires_at) <= now:
        record.request_hash = request_hash
        record.response_ciphertext = None
        record.created_at = now
        record.expires_at = now + TTL
    elif record.request_hash != request_hash:
        raise HTTPException(409, "Idempotency-Key reused with different payload")
    elif record.response_ciphertext:
        return None, json.loads(_fernet().decrypt(record.response_ciphertext.encode()))
    return record, None


def finish(record: IdempotencyRecord | None, result):
    if record is not None:
        payload = json.dumps(jsonable_encoder(result), separators=(",", ":"), ensure_ascii=False)
        record.response_ciphertext = _fernet().encrypt(payload.encode()).decode()
