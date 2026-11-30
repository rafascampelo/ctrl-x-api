from enum import StrEnum
from uuid import UUID

from pydantic import AwareDatetime, BaseModel


class ActivityCategory(StrEnum):
    PAIN = "pain"
    EXERCISE = "exercise"


class ProfessionalActivityEvent(BaseModel):
    id: UUID
    patient_id: UUID
    patient_name: str
    category: ActivityCategory
    title: str
    summary: str | None = None
    occurred_at: AwareDatetime
    intensity: int | None = None
    region: str | None = None


class ProfessionalActivityResponse(BaseModel):
    items: list[ProfessionalActivityEvent]
