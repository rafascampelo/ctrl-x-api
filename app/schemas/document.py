from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from app.repositories.auth import utc

MAX_TEXT_CHARS = 20000
OcrStatus = Literal["completed", "failed", "unsupported"]
UploaderRole = Literal["PATIENT", "PROFESSIONAL"]
OriginStatus = Literal["patient_account", "linked_professional_account"]
ReceiptStatus = Literal["not_applicable", "pending", "confirmed"]
ClinicalStatus = Literal["not_applicable", "pending", "validated", "rejected"]
DocumentKind = Literal["exam", "other"]
Title = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]


class UploadFields(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Title
    patient_id: UUID | None = None
    document_kind: DocumentKind = "other"


class DocumentReview(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extracted_text: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT_CHARS),
    ]


class ClinicalDecision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["validated", "rejected"]


class DocumentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    uploaded_by: UUID
    uploaded_by_role: UploaderRole
    origin_status: OriginStatus
    document_kind: DocumentKind
    title: str
    file_name: str
    content_type: str
    size_bytes: int
    ocr_status: OcrStatus
    ocr_error: str | None
    extracted_text: str | None
    is_verified: bool
    verified_at: datetime | None
    patient_ocr_review_required: bool
    receipt_status: ReceiptStatus
    receipt_confirmed_at: datetime | None
    clinical_status: ClinicalStatus
    clinical_reviewed_by: UUID | None
    clinical_reviewed_at: datetime | None
    created_at: datetime

    @field_validator("created_at", "verified_at", "receipt_confirmed_at", "clinical_reviewed_at")
    @classmethod
    def to_utc(cls, value: datetime | None):
        return utc(value) if value is not None else None


class DocumentPage(BaseModel):
    items: list[DocumentResponse]
    next_cursor: UUID | None


class DocumentEventResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    actor_id: UUID
    action: str
    created_at: datetime

    @field_validator("created_at")
    @classmethod
    def to_utc(cls, value: datetime):
        return utc(value)


class DocumentEventPage(BaseModel):
    items: list[DocumentEventResponse]
    next_cursor: str | None
