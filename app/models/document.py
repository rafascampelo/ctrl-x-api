from datetime import datetime
from uuid import uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.mysql import MEDIUMTEXT
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base
from app.models.user import User


class PrivateDocument(Base):
    __tablename__ = "private_documents"
    __table_args__ = (
        Index("ix_private_documents_patient_id", "patient_id", "id"),
        CheckConstraint("uploaded_by_role IN ('PATIENT', 'PROFESSIONAL')",
                        name="ck_document_uploader_role"),
        CheckConstraint("document_kind IN ('exam', 'other')", name="ck_document_kind"),
        CheckConstraint(
            "(document_kind = 'other' AND clinical_status = 'not_applicable') OR "
            "(document_kind = 'exam' AND clinical_status IN ('pending', 'validated', 'rejected'))",
            name="ck_document_kind_status",
        ),
        CheckConstraint(
            "(clinical_status IN ('not_applicable', 'pending') AND clinical_reviewed_by IS NULL "
            "AND clinical_reviewed_at IS NULL) OR "
            "(clinical_status IN ('validated', 'rejected') AND clinical_reviewed_by IS NOT NULL "
            "AND clinical_reviewed_at IS NOT NULL)", name="ck_document_clinical_status",
        ),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    patient_id: Mapped[str] = mapped_column(ForeignKey("patients.id"))
    uploaded_by: Mapped[str] = mapped_column(ForeignKey("users.id"))
    _uploaded_by_role: Mapped[str | None] = mapped_column("uploaded_by_role", String(12))
    uploader: Mapped[User] = relationship(foreign_keys=[uploaded_by])
    document_kind: Mapped[str] = mapped_column(String(10), default="other", server_default="other")
    storage_key: Mapped[str] = mapped_column(String(32), unique=True)
    title: Mapped[str] = mapped_column(String(150))
    file_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(32))
    size_bytes: Mapped[int]
    ocr_status: Mapped[str] = mapped_column(String(12))
    ocr_error: Mapped[str | None] = mapped_column(String(160))
    raw_text: Mapped[str | None] = mapped_column(Text().with_variant(MEDIUMTEXT(), "mysql"))
    reviewed_text: Mapped[str | None] = mapped_column(Text().with_variant(MEDIUMTEXT(), "mysql"))
    reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    receipt_confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    clinical_status: Mapped[str] = mapped_column(String(14), default="not_applicable",
                                                  server_default="not_applicable")
    clinical_reviewed_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    clinical_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))

    @property
    def is_verified(self):
        return self.verified_at is not None

    @property
    def uploaded_by_role(self):
        # An older API instance may still upload while the additive migration is rolling out.
        return self._uploaded_by_role or self.uploader.role.value

    @property
    def origin_status(self):
        return ("linked_professional_account" if self.uploaded_by_role == "PROFESSIONAL"
                else "patient_account")

    @property
    def extracted_text(self):
        return self.reviewed_text if self.is_verified else self.raw_text

    @property
    def patient_ocr_review_required(self):
        return self.uploaded_by_role == "PATIENT" and not self.is_verified

    @property
    def receipt_status(self):
        if self.uploaded_by_role == "PATIENT":
            return "not_applicable"
        return "confirmed" if self.receipt_confirmed_at else "pending"


class DocumentGrant(Base):
    __tablename__ = "document_grants"
    __table_args__ = (Index("ix_document_grants_link_id", "link_id", "document_id"),)

    document_id: Mapped[str] = mapped_column(ForeignKey("private_documents.id"), primary_key=True)
    link_id: Mapped[str] = mapped_column(ForeignKey("professional_links.id"), primary_key=True)
