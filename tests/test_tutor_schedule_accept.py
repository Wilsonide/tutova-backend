import pytest
from pydantic import ValidationError

from app.domain.session_bookings.schemas.booking import TutorScheduleAccept, BookingCreate
from app.domain.agreements.schemas.agreement import AgreementChangeRequest


def test_tutor_can_propose_first_lesson_independently_of_recurring_days_and_time():
    payload = TutorScheduleAccept(
        start_at="2027-01-05T15:00:00+01:00",  # Tuesday, 3 PM
        lesson_days=["SAT", "SUN"],
        lesson_start_time="10:00",  # recurring lessons at 10 AM
    )
    assert payload.start_at.weekday() == 1
    assert payload.lesson_days == ["SAT", "SUN"]
    assert payload.lesson_start_time == "10:00"


@pytest.mark.parametrize("value", ["3pm", "25:00", "12:60", "12:00:00", ""])
def test_tutor_acceptance_rejects_invalid_recurring_time(value):
    with pytest.raises(ValidationError):
        TutorScheduleAccept(
            start_at="2027-01-05T15:00:00+01:00",
            lesson_days=["SAT"],
            lesson_start_time=value,
        )


def test_tutor_acceptance_requires_timezone_for_first_lesson():
    with pytest.raises(ValidationError):
        TutorScheduleAccept(
            start_at="2027-01-05T15:00:00",
            lesson_days=["SAT"],
            lesson_start_time="10:00",
        )


def test_booking_start_date_does_not_have_to_be_one_of_the_selected_weekdays():
    payload = BookingCreate(
        start_at="2027-01-01T00:00:00+01:00",  # Friday
        duration_minutes=60,
        contract_months=1,
        preferred_lesson_days=["MON", "WED"],
    )
    assert payload.preferred_lesson_days == ["MON", "WED"]


def test_tutor_counterproposal_allows_first_lesson_outside_recurring_days_and_time():
    payload = AgreementChangeRequest(
        start_at="2027-01-05T15:00:00+01:00",  # Tuesday at 3 PM
        duration_minutes=60,
        lesson_days=["SAT", "SUN"],
        lesson_start_time="10:00",
        lesson_end_time="11:00",
        notes="These are my available recurring slots.",
    )
    assert payload.start_at.weekday() == 1
    assert payload.lesson_days == ["SAT", "SUN"]
    assert payload.lesson_start_time == "10:00"
