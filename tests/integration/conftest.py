import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, delete, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import get_settings
from app.db.base import Base
from app.db.session import get_db
from app.main import app
from app.models.auth import AuthEvent, AuthSession, LoginLimit, UsedRefreshToken
from app.models.clinical_record import ClinicalRecord, ClinicalRecordAmendment
from app.models.crefito_review import CrefitoReview
from app.models.document import DocumentGrant, PrivateDocument
from app.models.idempotency import IdempotencyRecord
from app.models.pain_entry import PainEntry
from app.models.prescription import PrescribedExercise, Prescription, PrescriptionCompletion
from app.models.professional_link import CareAuditEvent, ProfessionalLink
from app.models.user import Patient, Professional, User
from scripts.ci_database import validate_ci_database


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "synthetic-secret-for-tests-only-1234567890")
    monkeypatch.setenv("DATABASE_URL", "mysql+pymysql://unused:unused@localhost/unused")
    monkeypatch.setenv("APP_ENV", "test")
    get_settings.cache_clear()
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        validate_ci_database(url)
        engine = create_engine(url, hide_parameters=True)
    else:
        if os.environ.get("CI") == "true":
            pytest.fail("TEST_DATABASE_URL is required in CI")
        engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)

        @event.listens_for(engine, "connect")
        def enable_sqlite_foreign_keys(connection, _record):
            cursor = connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        Base.metadata.create_all(engine)

    def db_override():
        with Session(engine, expire_on_commit=False) as db:
            yield db

    app.dependency_overrides[get_db] = db_override
    with TestClient(app, base_url="https://testserver") as test_client:
        yield test_client
    app.dependency_overrides.clear()
    with Session(engine) as db:
        for model in (IdempotencyRecord, DocumentGrant, PrivateDocument, PrescriptionCompletion,
                      PrescribedExercise, Prescription,
                      ClinicalRecordAmendment, ClinicalRecord, CareAuditEvent, PainEntry,
                      ProfessionalLink, AuthEvent, UsedRefreshToken, AuthSession, LoginLimit,
                      Patient, CrefitoReview, Professional, User):
            db.execute(delete(model))
        db.commit()
    engine.dispose()
    get_settings.cache_clear()
