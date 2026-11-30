from datetime import date
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy.orm import Session

from app.core.idempotency import begin
from app.core.security import require_role
from app.db.session import get_db
from app.models.user import Role, User
from app.schemas.auth import ErrorResponse
from app.schemas.prescription import (
    CompletionCreate,
    CompletionResponse,
    ExerciseProgress,
    PrescriptionCreate,
    PrescriptionPage,
    PrescriptionResponse,
)
from app.services import prescription as service
from app.services.care import authorize_patient

router = IdempotencyRouter(
    tags=["exercise prescriptions"],
    responses={code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422)},
)
Database = Annotated[Session, Depends(get_db)]
PatientUser = Annotated[User, Depends(require_role(Role.PATIENT))]
ProfessionalUser = Annotated[User, Depends(require_role(Role.PROFESSIONAL))]
PageLimit = Annotated[int, Query(ge=1, le=100)]


@router.post("/patients/{patient_id}/prescriptions", response_model=PrescriptionResponse, status_code=201)
def create(patient_id: UUID, data: PrescriptionCreate, response: Response, db: Database, user: ProfessionalUser,
           idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None):
    response.headers["Cache-Control"] = "no-store"
    authorize_patient(db, user, str(patient_id))
    record, replay = begin(db, user.id, f"prescription.create:{patient_id}", idempotency_key, data)
    return replay if replay is not None else service.create(db, user, str(patient_id), data, record)


@router.get("/patients/{patient_id}/prescriptions", response_model=PrescriptionPage)
def professional_list(
    patient_id: UUID, response: Response, db: Database, user: ProfessionalUser,
    cursor: UUID | None = None, limit: PageLimit = 20,
):
    response.headers["Cache-Control"] = "no-store"
    return service.list_prescriptions(db, user, str(patient_id), str(cursor) if cursor else None, limit)


@router.get("/me/prescriptions", response_model=PrescriptionPage)
def patient_list(
    response: Response, db: Database, user: PatientUser, cursor: UUID | None = None, limit: PageLimit = 20,
):
    response.headers["Cache-Control"] = "no-store"
    return service.list_prescriptions(db, user, None, str(cursor) if cursor else None, limit)


@router.get("/me/prescriptions/{prescription_id}/progress", response_model=ExerciseProgress)
def patient_progress(
    prescription_id: UUID, occurrence_date: date, response: Response, db: Database, user: PatientUser,
):
    response.headers["Cache-Control"] = "no-store"
    return service.exercise_progress(db, user, None, str(prescription_id), occurrence_date)


@router.get("/patients/{patient_id}/prescriptions/{prescription_id}/progress", response_model=ExerciseProgress)
def professional_progress(
    patient_id: UUID, prescription_id: UUID, occurrence_date: date,
    response: Response, db: Database, user: ProfessionalUser,
):
    response.headers["Cache-Control"] = "no-store"
    return service.exercise_progress(db, user, str(patient_id), str(prescription_id), occurrence_date)


@router.post(
    "/me/prescriptions/{prescription_id}/completions", response_model=CompletionResponse, status_code=201,
    dependencies=[Depends(idempotency_guard)],
)
def complete(
    prescription_id: UUID, data: CompletionCreate, response: Response, db: Database, user: PatientUser,
    idempotency_key: Annotated[str | None, Header(alias="Idempotency-Key")] = None,
):
    response.headers["Cache-Control"] = "no-store"
    record, replay = begin(db, user.id, f"prescription.complete:{prescription_id}", idempotency_key, data)
    return replay if replay is not None else service.log_completion(db, user, str(prescription_id), data, record)
