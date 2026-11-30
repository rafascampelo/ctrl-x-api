from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Response
from sqlalchemy.orm import Session

from app.core.security import current_user, require_role
from app.db.session import get_db
from app.models.user import Role, User
from app.schemas.auth import ErrorResponse
from app.schemas.care import (
    LinkPage,
    LinkRequest,
    LinkResponse,
    PatientPage,
    ProfessionalProfileResponse,
    ProfileResponse,
    ProfileUpdate,
)
from app.services import care as service

router = APIRouter(tags=["care"], responses={
    code: {"model": ErrorResponse} for code in (401, 403, 404, 409, 422)
})
Database = Annotated[Session, Depends(get_db)]
Authenticated = Annotated[User, Depends(current_user)]
PatientUser = Annotated[User, Depends(require_role(Role.PATIENT))]
ProfessionalUser = Annotated[User, Depends(require_role(Role.PROFESSIONAL))]


@router.get("/me", response_model=ProfessionalProfileResponse | ProfileResponse)
def me(response: Response, user: Authenticated, db: Database):
    response.headers["Cache-Control"] = "no-store"
    return service.read_profile(db, user)


@router.patch("/me", response_model=ProfessionalProfileResponse | ProfileResponse)
def update_me(data: ProfileUpdate, response: Response, user: Authenticated, db: Database):
    response.headers["Cache-Control"] = "no-store"
    return service.update_profile(db, user, data)


@router.get("/me/professional-links", response_model=LinkPage)
def links(response: Response, user: Authenticated, db: Database,
          cursor: UUID | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    response.headers["Cache-Control"] = "no-store"
    return service.list_links(db, user, str(cursor) if cursor else None, limit)


@router.post("/me/professional-links", response_model=LinkResponse, status_code=201)
def request_link(
    data: LinkRequest, response: Response, user: PatientUser, db: Database,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=8, max_length=128)
    ] = None,
):
    response.headers["Cache-Control"] = "no-store"
    return service.request_link(db, user, str(data.professional_id), idempotency_key)


@router.post("/me/professional-links/{link_id}/accept", response_model=LinkResponse)
def accept_link(
    link_id: UUID, response: Response, user: ProfessionalUser, db: Database,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=8, max_length=128)
    ] = None,
):
    response.headers["Cache-Control"] = "no-store"
    return service.transition_link(db, user, str(link_id), accept=True, idempotency_key=idempotency_key)


@router.post("/me/professional-links/{link_id}/revoke", status_code=204)
def revoke_link(
    link_id: UUID, user: Authenticated, db: Database,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=8, max_length=128)
    ] = None,
):
    service.transition_link(db, user, str(link_id), accept=False, idempotency_key=idempotency_key)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/me/professional-links/{link_id}/reject", status_code=204)
def reject_link(
    link_id: UUID, user: ProfessionalUser, db: Database,
    idempotency_key: Annotated[
        str | None, Header(alias="Idempotency-Key", min_length=8, max_length=128)
    ] = None,
):
    service.transition_link(
        db, user, str(link_id), accept=False, reject=True, idempotency_key=idempotency_key,
    )
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.get("/patients/{patient_id}", response_model=ProfileResponse)
def patient(patient_id: UUID, response: Response, user: Authenticated, db: Database):
    response.headers["Cache-Control"] = "no-store"
    return service.read_patient(db, user, str(patient_id))


@router.get("/patients", response_model=PatientPage)
def patients(response: Response, user: ProfessionalUser, db: Database,
             cursor: UUID | None = None, limit: Annotated[int, Query(ge=1, le=100)] = 20):
    response.headers["Cache-Control"] = "no-store"
    return service.list_patients(db, user, str(cursor) if cursor else None, limit)
