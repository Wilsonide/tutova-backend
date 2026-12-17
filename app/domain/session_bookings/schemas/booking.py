import uuid
from datetime import date, datetime

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    model_validator,
)

from app.domain.session_bookings.models.lesson_booking import BookingStatus


class BookingCreate(BaseModel):
    """
    Created by a parent or adult learner to request a lesson session.
    The booking remains pending until the assigned tutor responds.
    """

    start_at: datetime
    duration_minutes: int = Field(ge=30, le=240)
    contract_months: int = Field(default=1, ge=1, le=2)
    preferred_lesson_days: list[str] = Field(min_length=1, max_length=7)
    monthly_arrangement_id: uuid.UUID | None = None
    meeting_link: str | None = Field(default=None, max_length=1000)
    lesson_notes: str | None = Field(default=None, max_length=3000)

    @model_validator(mode="after")
    def validate_preferred_days(self):
        allowed = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        normalized = [day.strip().upper() for day in self.preferred_lesson_days]
        if len(set(normalized)) != len(normalized) or any(day not in allowed for day in normalized):
            raise ValueError("Select one or more valid lesson days.")
        self.preferred_lesson_days = normalized
        return self

    @model_validator(mode="after")
    def validate_start_time(self):
        if self.start_at.tzinfo is None or self.start_at.utcoffset() is None:
            raise ValueError("start_at must include a timezone.")

        return self


class BookingDecline(BaseModel):
    """Optional reason supplied by the tutor when declining a request."""

    reason: str | None = Field(default=None, max_length=1000)


class BookingCancel(BaseModel):
    """Reason supplied by a participant when cancelling a booking."""

    reason: str = Field(min_length=3, max_length=1000)


class BookingResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    payment_required: bool = False

    id: uuid.UUID
    tutoring_request_id: uuid.UUID
    tutor_profile_id: uuid.UUID
    requester_user_id: uuid.UUID

    start_at: datetime
    end_at: datetime
    duration_minutes: int

    monthly_fee: float | None = None
    gross_amount_minor: int | None = None
    monthly_arrangement_id: uuid.UUID | None = None
    currency: str = "NGN"

    status: BookingStatus

    meeting_link: str | None
    location_id: uuid.UUID | None
    lesson_notes: str | None

    cancellation_reason: str | None

    confirmed_at: datetime | None
    cancelled_at: datetime | None
    completed_at: datetime | None

    created_at: datetime
    updated_at: datetime

    tutor_completed_at: datetime | None
    learner_acknowledged_at: datetime | None

    disputed_at: datetime | None
    dispute_reason: str | None

    acknowledgement_deadline_at: datetime | None
    acknowledgement_reminder_sent_at: datetime | None

    admin_review_required_at: datetime | None
    admin_reviewed_at: datetime | None
    admin_reviewed_by_user_id: uuid.UUID | None
    admin_review_notes: str | None

    # Display fields populated by list endpoints to avoid one API call per tutor.
    tutor_name: str | None = None
    tutor_account_status: str | None = None
    tutor_profile_picture_url: str | None = None
    requester_name: str | None = None
    subject_name: str | None = None
    tutoring_mode: str | None = None
    location_name: str | None = None
    requester_email: str | None = None
    requester_phone: str | None = None
    contract_start_date: date | None = None
    contract_end_date: date | None = None
    contract_months: int | None = None
    monthly_fee_minor: int | None = None
    arrangement_status: str | None = None
    preferred_lesson_days: list[str] = Field(default_factory=list)
    agreement_id: uuid.UUID | None = None
    agreement_status: str | None = None
    agreement_revision: int | None = None
    agreement_terms: dict | None = None
    meet_greet_at: datetime | None = None
    payment_status: str | None = None
    payment_amount_minor: int | None = None


class BookingDispute(BaseModel):
    reason: str = Field(min_length=10, max_length=2000)


class BookingAccept(BaseModel):
    """Legacy booking acceptance payload. New monthly schedules use agreements."""

    meeting_link: str | None = Field(default=None, max_length=1000)


class TutorScheduleAccept(BaseModel):
    """Tutor's independent proposal for the first lesson and recurring schedule."""

    start_at: datetime
    duration_minutes: int | None = Field(default=None, ge=30, le=240)
    lesson_days: list[str] = Field(min_length=1, max_length=7)
    lesson_start_time: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")

    @model_validator(mode="after")
    def validate_schedule(self):
        if self.start_at.tzinfo is None or self.start_at.utcoffset() is None:
            raise ValueError("The first lesson date and time must include a timezone.")
        allowed = {"MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"}
        normalized = [day.strip().upper() for day in self.lesson_days]
        if len(set(normalized)) != len(normalized) or any(day not in allowed for day in normalized):
            raise ValueError("Select one or more valid recurring lesson days.")
        self.lesson_days = normalized
        return self


class BookingMeetingLinkUpdate(BaseModel):
    meeting_link: str = Field(min_length=8, max_length=1000)


class AdminBookingReview(BaseModel):
    resolution: str = Field(pattern=r"^(RETURN_TO_LEARNER_ACKNOWLEDGEMENT|CANCEL_BOOKING)$")
    notes: str = Field(min_length=5, max_length=3000)
