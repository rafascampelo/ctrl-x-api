from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy.orm import Session

from app.core.security import require_role
from app.db.session import get_db
from app.models.user import Role, User
from app.schemas.auth import ErrorResponse
from app.schemas.professional_activity import ProfessionalActivityResponse
from app.services import professional_activity as service

router = APIRouter(tags=["professional activity"], responses={
    code: {"model": ErrorResponse} for code in (401, 403, 404, 422)
})
Database = Annotated[Session, Depends(get_db)]
ProfessionalUser = Annotated[User, Depends(require_role(Role.PROFESSIONAL))]
Day = Annotated[str, Query(pattern=r"^\d{4}-\d{2}-\d{2}$")]
Timezone = Annotated[str, Query(min_length=1, max_length=100)]


@router.get("/professional/activity", response_model=ProfessionalActivityResponse)
def daily_activity(
    response: Response,
    user: ProfessionalUser,
    db: Database,
    date: Day,
    timezone: Timezone = "UTC",
    patient_id: UUID | None = None,
):
    response.headers["Cache-Control"] = "no-store"
    return service.daily_activity(db, user, date, timezone, patient_id)
