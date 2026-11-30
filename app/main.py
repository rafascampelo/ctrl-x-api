import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.endpoints.auth import router as auth_router
from app.api.v1.endpoints.care import router as care_router
from app.api.v1.endpoints.clinical_record import router as clinical_record_router
from app.api.v1.endpoints.document import router as document_router
from app.api.v1.endpoints.history import router as history_router
from app.api.v1.endpoints.pain import router as pain_router
from app.api.v1.endpoints.prescription import router as prescription_router
from app.api.v1.idempotency import IdempotencyReplay
from app.core.config import CorsSettings
from app.core.security import SESSION_REMAINING_HEADER
from app.db.session import database_ready, get_engine


@asynccontextmanager
async def lifespan(_app: FastAPI):
    yield
    if get_engine.cache_info().currsize:
        get_engine().dispose()
        get_engine.cache_clear()


app = FastAPI(title="Ctrl X API", version="0.1.0", lifespan=lifespan)

origins = CorsSettings().origins
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True,
                   allow_methods=["GET", "POST", "PATCH", "DELETE"],
                   allow_headers=["Content-Type", "Idempotency-Key"],
                   expose_headers=["Retry-After", SESSION_REMAINING_HEADER])
app.include_router(auth_router, prefix="/api/v1")
app.include_router(care_router, prefix="/api/v1")
app.include_router(clinical_record_router, prefix="/api/v1")
app.include_router(document_router, prefix="/api/v1")
app.include_router(history_router, prefix="/api/v1")
app.include_router(pain_router, prefix="/api/v1")
app.include_router(prescription_router, prefix="/api/v1")


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    if request.url.path.startswith("/api/v1"):
        response.headers["Cache-Control"] = "no-store"
    if os.environ.get("APP_ENV") == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse(status_code=422, content={"detail": "Invalid request payload"})


@app.exception_handler(IdempotencyReplay)
async def idempotency_replay(request: Request, exc: IdempotencyReplay):
    return Response(
        content=exc.body,
        status_code=exc.status_code,
        headers={**exc.headers, "Cache-Control": "no-store"},
    )


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/db", responses={503: {"description": "Database unavailable"}})
def health_db(response: Response) -> dict[str, str]:
    response.headers["Cache-Control"] = "no-store"
    if database_ready():
        return {"status": "ok"}
    response.status_code = 503
    return {"status": "unavailable"}
