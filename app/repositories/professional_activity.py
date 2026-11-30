from datetime import datetime
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.pain_entry import PainEntry
from app.models.prescription import PrescribedExercise, Prescription, PrescriptionCompletion
from app.models.professional_link import LinkStatus, ProfessionalLink
from app.models.user import Patient


def active_patients(db: Session, professional_id: str):
    return list(db.scalars(
        select(Patient)
        .join(ProfessionalLink, ProfessionalLink.patient_id == Patient.id)
        .where(
            ProfessionalLink.professional_id == professional_id,
            ProfessionalLink.status == LinkStatus.ACTIVE,
        )
        .order_by(Patient.full_name, Patient.id),
    ))


def events(
    db: Session,
    professional_id: str,
    start: datetime,
    end: datetime,
    patient_id: UUID | None = None,
):
    scope = (
        ProfessionalLink.professional_id == professional_id,
        ProfessionalLink.status == LinkStatus.ACTIVE,
    )
    patient_filter = (
        [Patient.id == str(patient_id)] if patient_id is not None else []
    )

    pain_events = (
        select(
            PainEntry.id.label("id"),
            PainEntry.patient_id.label("patient_id"),
            Patient.full_name.label("patient_name"),
            PainEntry.occurred_at.label("occurred_at"),
            PainEntry.region.label("region"),
            PainEntry.intensity.label("intensity"),
        )
        .join(Patient, Patient.id == PainEntry.patient_id)
        .join(ProfessionalLink, ProfessionalLink.patient_id == Patient.id)
        .where(
            *scope,
            *patient_filter,
            PainEntry.occurred_at >= start,
            PainEntry.occurred_at < end,
        )
    )
    exercise_events = (
        select(
            PrescriptionCompletion.id.label("id"),
            Prescription.patient_id.label("patient_id"),
            Patient.full_name.label("patient_name"),
            PrescriptionCompletion.completed_at.label("occurred_at"),
            PrescribedExercise.name.label("exercise_name"),
            Prescription.title.label("prescription_title"),
        )
        .join(
            Prescription,
            Prescription.id == PrescriptionCompletion.prescription_id,
        )
        .join(PrescribedExercise, PrescribedExercise.id == PrescriptionCompletion.exercise_id)
        .join(Patient, Patient.id == Prescription.patient_id)
        .join(ProfessionalLink, ProfessionalLink.patient_id == Patient.id)
        .where(
            *scope,
            *patient_filter,
            PrescriptionCompletion.completed_at >= start,
            PrescriptionCompletion.completed_at < end,
        )
    )
    pain_rows = db.execute(pain_events).mappings().all()
    exercise_rows = db.execute(exercise_events).mappings().all()
    return pain_rows, exercise_rows
