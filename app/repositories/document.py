from datetime import datetime

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session, joinedload

from app.models.document import DocumentGrant, PrivateDocument
from app.models.professional_link import CareAuditEvent

STATE_ACTIONS = (
    "document_uploaded", "document_ocr_reviewed", "document_receipt_confirmed",
    "document_clinical_validated", "document_clinical_rejected",
    "document_access_granted", "document_access_revoked",
)


def patient_id_for(db: Session, document_id: str):
    return db.scalar(select(PrivateDocument.patient_id).where(PrivateDocument.id == document_id))


def document(db: Session, document_id: str):
    return db.scalar(select(PrivateDocument).where(PrivateDocument.id == document_id).with_for_update())


def grant(db: Session, document_id: str, link_id: str):
    return db.get(DocumentGrant, (document_id, link_id), with_for_update=True)


def documents(db: Session, patient_id: str, link_id: str | None, cursor: str | None, limit: int):
    query = select(PrivateDocument).options(joinedload(PrivateDocument.uploader)).where(
        PrivateDocument.patient_id == patient_id,
    )
    if link_id is not None:
        query = query.join(DocumentGrant).where(DocumentGrant.link_id == link_id).with_for_update()
    if cursor:
        query = query.where(PrivateDocument.id < cursor)
    return list(db.scalars(query.order_by(PrivateDocument.id.desc()).limit(limit + 1)))


def events(db: Session, document_id: str, patient_id: str,
           cursor: tuple[datetime, str] | None, limit: int):
    query = select(CareAuditEvent).where(
        CareAuditEvent.resource_id == document_id,
        CareAuditEvent.patient_id == patient_id,
        CareAuditEvent.action.in_(STATE_ACTIONS),
    )
    if cursor is not None:
        timestamp, event_id = cursor
        query = query.where(or_(
            CareAuditEvent.created_at < timestamp,
            and_(CareAuditEvent.created_at == timestamp, CareAuditEvent.id < event_id),
        ))
    return list(db.scalars(query.order_by(
        CareAuditEvent.created_at.desc(), CareAuditEvent.id.desc(),
    ).limit(limit + 1)))
