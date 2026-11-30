import base64
import binascii
import hashlib
import hmac
import json
import re
import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response
from fastapi.routing import APIRoute
from python_multipart.exceptions import MultipartParseError
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from app.core.config import get_settings
from app.core.document_config import MAX_MULTIPART_BYTES
from app.core.security import current_user
from app.db.session import get_db
from app.models.idempotency import IdempotencyRecord
from app.models.user import User

RECORD_TTL = timedelta(hours=24)
MAX_KEY_LENGTH = 255
RETRY_AFTER = "1"
REPLAY_HEADERS = {"content-type", "content-disposition", "location"}
KEY_PATTERN = re.compile(r"[\x21-\x7e]{1,255}")


class IdempotencyReplay(Exception):
    def __init__(self, status_code: int, body: bytes, headers: dict[str, str]):
        self.status_code = status_code
        self.body = body
        self.headers = headers


@dataclass(frozen=True)
class IdempotencyContext:
    db: Session
    key_hash: str


def _secret() -> bytes:
    return get_settings().secret_key.get_secret_value().encode()


def _digest(secret: bytes, purpose: bytes, value: bytes) -> str:
    return hmac.new(secret, b"ctrlx-idempotency:" + purpose + b"\0" + value,
                    hashlib.sha256).hexdigest()


def _encryption_key(secret: bytes) -> bytes:
    return hmac.new(secret, b"ctrlx-idempotency:response-encryption:v1",
                    hashlib.sha256).digest()


def _encrypt_response(secret: bytes, key_hash: str, payload: bytes) -> str:
    nonce = secrets.token_bytes(12)
    encrypted = AESGCM(_encryption_key(secret)).encrypt(nonce, payload, key_hash.encode())
    return base64.urlsafe_b64encode(nonce + encrypted).decode("ascii")


def _decrypt_response(secret: bytes, key_hash: str, ciphertext: str) -> IdempotencyReplay:
    try:
        packed = base64.urlsafe_b64decode(ciphertext)
        if len(packed) < 13:
            raise ValueError
        payload = AESGCM(_encryption_key(secret)).decrypt(
            packed[:12], packed[12:], key_hash.encode(),
        )
        decoded = json.loads(payload)
        status_code = decoded["status_code"]
        body = base64.b64decode(decoded["body"], validate=True)
        headers = decoded["headers"]
        if (
            not isinstance(status_code, int)
            or not 200 <= status_code < 300
            or not isinstance(headers, dict)
            or any(
                not isinstance(name, str)
                or name.lower() not in REPLAY_HEADERS
                or not isinstance(value, str)
                for name, value in headers.items()
            )
        ):
            raise ValueError
    except (InvalidTag, binascii.Error, KeyError, TypeError, UnicodeDecodeError, ValueError):
        raise HTTPException(503, "Stored idempotent response is unavailable") from None
    return IdempotencyReplay(status_code, body, headers)


async def _read_limited_body(request: Request) -> bytes:
    body = getattr(request, "_body", None)
    if isinstance(body, bytes):
        if len(body) > MAX_MULTIPART_BYTES:
            raise HTTPException(413, "Request exceeds the configured size limit")
        return body

    chunks = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_MULTIPART_BYTES:
            raise HTTPException(413, "Request exceeds the configured size limit")
        chunks.append(chunk)
    body = b"".join(chunks)
    request._body = body
    return body


async def _multipart_digest(request: Request, body: bytes) -> bytes:
    async def chunks():
        for start in range(0, len(body), 64 * 1024):
            yield body[start:start + 64 * 1024]

    try:
        form = await MultiPartParser(
            request.headers, chunks(), max_files=1, max_fields=2, max_part_size=2048,
        ).parse()
    except (MultiPartException, MultipartParseError):
        return body

    parts = []
    try:
        for name, value in form.multi_items():
            if isinstance(value, UploadFile):
                digest = hashlib.sha256()
                while chunk := await value.read(64 * 1024):
                    digest.update(chunk)
                parts.append({
                    "field": name,
                    "kind": "file",
                    "filename": value.filename,
                    "content_type": value.content_type,
                    "size": value.size,
                    "sha256": digest.hexdigest(),
                })
            else:
                parts.append({"field": name, "kind": "text", "value": value})
    finally:
        await form.close()
    parts.sort(key=lambda part: json.dumps(part, sort_keys=True, ensure_ascii=False))
    return json.dumps(parts, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


async def _request_hash(request: Request, user_id: str, secret: bytes) -> str:
    body = await _read_limited_body(request)
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type == "multipart/form-data":
        canonical_body = await _multipart_digest(request, body)
    elif content_type == "application/json":
        try:
            parsed_body = json.loads(body)
            canonical_body = json.dumps(
                parsed_body, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
            ).encode()
        except (json.JSONDecodeError, UnicodeDecodeError):
            canonical_body = body
    else:
        canonical_body = body

    request_parts = (
        request.method.encode(),
        request.url.path.encode(),
        request.url.query.encode(),
        user_id.encode(),
        content_type.encode(),
        canonical_body,
    )
    return _digest(secret, b"request", b"\0".join(request_parts))


def _replay_or_conflict(
    record: IdempotencyRecord,
    request_hash: str,
    key_hash: str,
    secret: bytes,
) -> None:
    if record.request_hash != request_hash:
        raise HTTPException(409, "Idempotency key was already used for a different request")
    if record.response_ciphertext is None:
        raise HTTPException(
            409,
            "A request with this idempotency key is still in progress",
            headers={"Retry-After": RETRY_AFTER},
        )
    raise _decrypt_response(secret, key_hash, record.response_ciphertext)


async def idempotency_guard(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(current_user)],
    key: Annotated[str | None, Header(alias="Idempotency-Key", max_length=MAX_KEY_LENGTH)] = None,
) -> None:
    if request.method != "POST":
        return
    if key is None:
        return
    if len(key) > MAX_KEY_LENGTH or not KEY_PATTERN.fullmatch(key):
        raise HTTPException(422, "Invalid Idempotency-Key")

    secret = _secret()
    key_hash = _digest(secret, b"key", f"{user.id}\0{request.url.path}\0{key}".encode())
    request_hash = await _request_hash(request, str(user.id), secret)
    now = datetime.now(UTC).replace(microsecond=0)

    db.execute(delete(IdempotencyRecord).where(IdempotencyRecord.expires_at <= now))
    record = db.scalar(
        select(IdempotencyRecord).where(
            IdempotencyRecord.key_hash == key_hash,
        ).with_for_update(),
    )
    if record is not None:
        db.commit()
        _replay_or_conflict(record, request_hash, key_hash, secret)

    db.add(IdempotencyRecord(
        key_hash=key_hash,
        request_hash=request_hash,
        response_ciphertext=None,
        created_at=now,
        expires_at=now + RECORD_TTL,
    ))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        record = db.scalar(
            select(IdempotencyRecord).where(
                IdempotencyRecord.key_hash == key_hash,
            ).with_for_update(),
        )
        if record is None:
            raise
        _replay_or_conflict(record, request_hash, key_hash, secret)
    request.state.idempotency_context = IdempotencyContext(db=db, key_hash=key_hash)


def _discard_pending(context: IdempotencyContext) -> None:
    context.db.rollback()
    record = context.db.get(IdempotencyRecord, context.key_hash)
    if record is not None and record.response_ciphertext is None:
        context.db.delete(record)
        context.db.commit()


class IdempotencyRoute(APIRoute):
    def get_route_handler(self):
        original_handler = super().get_route_handler()

        async def handler(request: Request) -> Response:
            try:
                response = await original_handler(request)
            except Exception:
                context = getattr(request.state, "idempotency_context", None)
                if context is not None:
                    _discard_pending(context)
                raise

            context = getattr(request.state, "idempotency_context", None)
            if context is None:
                return response
            if not 200 <= response.status_code < 300:
                _discard_pending(context)
                return response

            body = getattr(response, "body", None)
            if not isinstance(body, bytes):
                _discard_pending(context)
                raise TypeError("Idempotency requires a buffered response")
            record = context.db.get(IdempotencyRecord, context.key_hash)
            if record is None:
                raise RuntimeError("Idempotency reservation disappeared before completion")
            payload = json.dumps({
                "status_code": response.status_code,
                "headers": {
                    name: response.headers[name]
                    for name in REPLAY_HEADERS
                    if name in response.headers
                },
                "body": base64.b64encode(body).decode("ascii"),
            }, separators=(",", ":")).encode()
            record.response_ciphertext = _encrypt_response(
                _secret(), context.key_hash, payload,
            )
            context.db.commit()
            return response

        return handler


class IdempotencyRouter(APIRouter):
    def __init__(self, *args, **kwargs):
        kwargs["route_class"] = IdempotencyRoute
        super().__init__(*args, **kwargs)
