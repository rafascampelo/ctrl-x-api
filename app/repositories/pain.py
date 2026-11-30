from datetime import datetime
from typing import Literal

from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from app.models.pain_entry import PainEntry


def owned_entry(db: Session, entry_id: str, patient_id: str):
    return db.scalar(select(PainEntry).where(
        PainEntry.id == entry_id, PainEntry.patient_id == patient_id,
    ).with_for_update())


def intensities(db: Session, patient_id: str, start: datetime, end: datetime):
    return db.execute(select(PainEntry.occurred_at, PainEntry.intensity).where(
        PainEntry.patient_id == patient_id,
        PainEntry.occurred_at >= start,
        PainEntry.occurred_at < end,
    ).order_by(PainEntry.occurred_at.desc(), PainEntry.id.desc()).execution_options(yield_per=512))


def entries(db: Session, patient_id: str, start: datetime | None, end: datetime | None,
            cursor: tuple[datetime, str] | None, limit: int,
            region: str | None = None, min_intensity: int | None = None,
            max_intensity: int | None = None, order: Literal["asc", "desc"] = "desc"):
    query = select(PainEntry).where(PainEntry.patient_id == patient_id)
    if start is not None:
        query = query.where(PainEntry.occurred_at >= start)
    if end is not None:
        query = query.where(PainEntry.occurred_at < end)
    if region is not None:
        query = query.where(PainEntry.region == region)
    if min_intensity is not None:
        query = query.where(PainEntry.intensity >= min_intensity)
    if max_intensity is not None:
        query = query.where(PainEntry.intensity <= max_intensity)
    if cursor is not None:
        timestamp, entry_id = cursor
        if order == "asc":
            query = query.where(or_(
                PainEntry.occurred_at > timestamp,
                and_(PainEntry.occurred_at == timestamp, PainEntry.id > entry_id),
            ))
        else:
            query = query.where(or_(
                PainEntry.occurred_at < timestamp,
                and_(PainEntry.occurred_at == timestamp, PainEntry.id < entry_id),
            ))
    direction = (PainEntry.occurred_at.asc(), PainEntry.id.asc()) if order == "asc" else (
        PainEntry.occurred_at.desc(), PainEntry.id.desc())
    return list(db.scalars(query.order_by(*direction).limit(limit + 1)))
