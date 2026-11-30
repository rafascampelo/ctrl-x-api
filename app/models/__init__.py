"""Register ORM models for Alembic."""

from app.models.auth import AuthEvent, AuthSession, LoginLimit, UsedRefreshToken
from app.models.clinical_record import ClinicalRecord, ClinicalRecordAmendment
from app.models.crefito_review import CrefitoReview
from app.models.document import DocumentGrant, PrivateDocument
from app.models.idempotency import IdempotencyRecord
from app.models.pain_entry import PainEntry
from app.models.prescription import PrescribedExercise, Prescription, PrescriptionCompletion
from app.models.professional_link import CareAuditEvent, LinkStatus, ProfessionalLink
from app.models.user import Patient, Professional, Role, User

__all__ = [
    "AuthEvent",
    "AuthSession",
    "CareAuditEvent",
    "ClinicalRecord",
    "ClinicalRecordAmendment",
    "CrefitoReview",
    "DocumentGrant",
    "IdempotencyRecord",
    "LinkStatus",
    "LoginLimit",
    "PainEntry",
    "Patient",
    "PrescribedExercise",
    "Prescription",
    "PrescriptionCompletion",
    "PrivateDocument",
    "Professional",
    "ProfessionalLink",
    "Role",
    "UsedRefreshToken",
    "User",
]
