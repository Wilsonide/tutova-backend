import uuid
from urllib.parse import urlsplit
from datetime import date, datetime
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from app.domain.agreements.models.tutoring_agreement import AgreementStatus

class AgreementChangeRequest(BaseModel):
    start_at: datetime
    duration_minutes: int = Field(ge=30, le=240)
    meeting_link: str | None = Field(default=None, max_length=1000)
    location_id: uuid.UUID | None = None
    lesson_notes: str | None = Field(default=None, max_length=3000)
    notes: str = Field(min_length=5, max_length=3000)
    lesson_days: list[str] = Field(min_length=1, max_length=7)
    lesson_start_time: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    lesson_end_time: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")

    @field_validator("lesson_days")
    @classmethod
    def validate_days(cls, value: list[str]) -> list[str]:
        allowed = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        normalized = [day.strip().upper() for day in value]
        if len(set(normalized)) != len(normalized) or any(day not in allowed for day in normalized):
            raise ValueError("Select one or more valid weekdays.")
        return normalized

    @model_validator(mode="after")
    def validate_start_at_timezone(self):
        if self.start_at.tzinfo is None or self.start_at.utcoffset() is None:
            raise ValueError("The first lesson date and time must include a timezone.")
        return self

    @model_validator(mode="after")
    def validate_time_range(self):
        if self.lesson_start_time >= self.lesson_end_time:
            raise ValueError("Lesson end time must be later than the start time.")
        return self


class LearnerScheduleProposal(BaseModel):
    start_at: datetime
    duration_minutes: int = Field(ge=30, le=240)
    lesson_days: list[str] = Field(min_length=1, max_length=7)
    lesson_start_time: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    notes: str = Field(min_length=5, max_length=3000)

    @field_validator("lesson_days")
    @classmethod
    def validate_days(cls, value: list[str]) -> list[str]:
        allowed = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        normalized = [day.strip().upper() for day in value]
        if len(set(normalized)) != len(normalized) or any(day not in allowed for day in normalized):
            raise ValueError("Select one or more valid weekdays.")
        return normalized

    @model_validator(mode="after")
    def validate_datetime(self):
        if self.start_at.tzinfo is None or self.start_at.utcoffset() is None:
            raise ValueError("The first lesson date and time must include a timezone.")
        return self


class MeetAndGreetUpdate(BaseModel):
    meet_greet_at: datetime
    meeting_link: str | None = Field(default=None, max_length=1000)

    @field_validator("meeting_link")
    @classmethod
    def validate_meeting_link(cls, value: str | None) -> str | None:
        if value is None or not value.strip():
            return None
        value = value.strip()
        parsed = urlsplit(value)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("Meeting link must be a valid http:// or https:// URL.")
        return value

    @model_validator(mode="after")
    def validate_meet_greet(self):
        if self.meet_greet_at.tzinfo is None or self.meet_greet_at.utcoffset() is None:
            raise ValueError("Meet-and-greet time must include a timezone.")
        return self


class AgreementLearnerDecision(BaseModel):
    decision: str = Field(pattern=r"^(ACCEPT|CANCEL)$")
    notes: str | None = Field(default=None, max_length=3000)

class AgreementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    booking_id: uuid.UUID
    tutoring_request_id: uuid.UUID
    requester_user_id: uuid.UUID
    tutor_profile_id: uuid.UUID
    status: AgreementStatus
    revision: int
    terms: dict
    revision_history: list
    tutor_reviewed_at: datetime | None
    learner_accepted_at: datetime | None
    tutor_notes: str | None
    learner_notes: str | None
    created_at: datetime
    updated_at: datetime
    tutor_name: str | None = None
    requester_name: str | None = None
    learner_name: str | None = None
    contract_start_date: date | None = None
    contract_end_date: date | None = None
    venue: str | None = None
    meeting_link: str | None = None
    payment_completed: bool = False
