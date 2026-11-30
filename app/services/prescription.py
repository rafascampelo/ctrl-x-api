from datetime import UTC, datetime

from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.idempotency import begin, finish
from app.models.prescription import PrescribedExercise, Prescription, PrescriptionCompletion
from app.models.user import User
from app.repositories import care, prescription
from app.schemas.prescription import (
    CompletionCreate,
    CompletionResponse,
    PrescriptionCreate,
    PrescriptionResponse,
)
from app.services.care import authorize_patient, own_profile
from app.services.pain import patient_owner


def create(
    db: Session, user: User, patient_id: str, data: PrescriptionCreate,
    idempotency_key: str | None = None,
):
    authorize_patient(db, user, patient_id)
    idempotency, replay = begin(
        db, str(user.id), f"prescription.create:{patient_id}", idempotency_key, data,
    )
    if replay is not None:
        return PrescriptionResponse.model_validate(replay)
    professional = own_profile(db, user)
    routine = Prescription(
        patient_id=patient_id,
        professional=professional,
        created_at=datetime.now(UTC).replace(microsecond=0),
        **data.model_dump(exclude={"exercises"}),
        exercises=[
            PrescribedExercise(position=position, **exercise.model_dump())
            for position, exercise in enumerate(data.exercises)
        ],
    )
    db.add(routine)
    db.flush()
    result = PrescriptionResponse.model_validate(routine)
    care.audit(db, user, "prescription_created", routine.id, patient_id)
    finish(idempotency, result)
    db.commit()
    return result


def list_prescriptions(db: Session, user: User, patient_id: str | None, cursor: str | None, limit: int):
    patient = (patient_owner(db, user) if patient_id is None
               else authorize_patient(db, user, patient_id))
    rows = prescription.prescriptions(db, patient.id, cursor, limit)
    items = [PrescriptionResponse.model_validate(row) for row in rows[:limit]]
    care.audit(db, user, "prescriptions_viewed", patient.id, patient.id)
    db.commit()
    return {"items": items, "next_cursor": rows[limit - 1].id if len(rows) > limit else None}


def log_completion(db: Session, user: User, prescription_id: str, data: CompletionCreate,
                   idempotency_key: str | None = None):
    patient = patient_owner(db, user)
    if prescription.scoped_prescription_id(db, patient.id, prescription_id) is None:
        raise HTTPException(404, "Prescription not found")
    if prescription.exercise(db, prescription_id, str(data.exercise_id)) is None:
        raise HTTPException(404, "Exercise not found")
    idempotency, replay = begin(
        db, str(user.id), f"prescription.complete:{prescription_id}", idempotency_key, data,
    )
    if replay is not None:
        return CompletionResponse.model_validate(replay), True
    existing = prescription.completion(db, str(data.exercise_id), data.occurrence_date)
    if existing is not None:
        result = CompletionResponse.model_validate(existing)
        finish(idempotency, result)
        if idempotency is not None:
            db.commit()
        return result, False

    completion = PrescriptionCompletion(
        prescription_id=prescription_id,
        exercise_id=str(data.exercise_id),
        occurrence_date=data.occurrence_date,
        responsible_user_id=user.id,
        notes=data.notes,
        completed_at=datetime.now(UTC).replace(microsecond=0),
    )
    db.add(completion)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        existing = prescription.completion(db, str(data.exercise_id), data.occurrence_date)
        if existing is None:
            raise
        result = CompletionResponse.model_validate(existing)
        idempotency, replay = begin(
            db, str(user.id), f"prescription.complete:{prescription_id}", idempotency_key, data,
        )
        if replay is not None:
            return CompletionResponse.model_validate(replay), True
        finish(idempotency, result)
        if idempotency is not None:
            db.commit()
        return result, False
    result = CompletionResponse.model_validate(completion)
    care.audit(db, user, "prescription_completion_created", completion.id, patient.id)
    finish(idempotency, result)
    db.commit()
    return result, True


def exercise_progress(db: Session, user: User, patient_id: str | None, prescription_id: str,
                     occurrence_date):
    patient = (patient_owner(db, user) if patient_id is None
               else authorize_patient(db, user, patient_id))
    routine = db.get(Prescription, prescription_id)
    if routine is None or routine.patient_id != patient.id:
        raise HTTPException(404, "Prescription not found")
    rows = prescription.occurrence_completions(db, prescription_id, occurrence_date)
    completed_ids = [row.exercise_id for row in rows if row.exercise_id is not None]
    exercise_count = len(routine.exercises)
    completed_count = len(set(completed_ids))
    care.audit(db, user, "prescription_progress_viewed", prescription_id, patient.id)
    db.commit()
    return {
        "occurrence_date": occurrence_date,
        "exercise_count": exercise_count,
        "completed_count": completed_count,
        "completed_exercise_ids": completed_ids,
        "is_complete": completed_count == exercise_count,
    }
