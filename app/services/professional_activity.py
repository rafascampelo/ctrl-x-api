from uuid import UUID

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.models.user import Role, User
from app.repositories import care, professional_activity
from app.repositories.auth import utc
from app.schemas.professional_activity import (
    ActivityCategory,
    ProfessionalActivityEvent,
)
from app.services.care import authorize_patient, own_profile
from app.services.history import local_period


def daily_activity(
    db: Session,
    user: User,
    day: str,
    timezone: str,
    patient_id: UUID | None = None,
):
    if user.role != Role.PROFESSIONAL:
        raise HTTPException(403, "Forbidden")
    _, start, end = local_period(timezone, None, day)
    if start is None or end is None:
        raise HTTPException(422, "Invalid date or timezone")

    professional = own_profile(db, user)
    if patient_id is None:
        patients = professional_activity.active_patients(db, professional.id)
    else:
        patients = [authorize_patient(db, user, str(patient_id))]

    for patient in patients:
        care.audit(
            db, user, "professional_activity_viewed", patient.id, patient.id,
        )

    pain_rows, exercise_rows = professional_activity.events(
        db, professional.id, start, end, patient_id,
    )
    items = [
        ProfessionalActivityEvent(
            id=row["id"],
            patient_id=row["patient_id"],
            patient_name=row["patient_name"],
            category=ActivityCategory.PAIN,
            title="Registro de dor",
            summary=None,
            occurred_at=utc(row["occurred_at"]),
            intensity=row["intensity"],
            region=row["region"],
        )
        for row in pain_rows
    ]
    items.extend(
        ProfessionalActivityEvent(
            id=row["id"],
            patient_id=row["patient_id"],
            patient_name=row["patient_name"],
            category=ActivityCategory.EXERCISE,
            title=row["exercise_name"],
            summary=row["prescription_title"],
            occurred_at=utc(row["occurred_at"]),
        )
        for row in exercise_rows
    )
    items.sort(key=lambda item: (item.occurred_at, str(item.id)), reverse=True)
    db.commit()
    return {"items": items}
