import pytest
from pydantic import ValidationError

from app.domain.session_bookings.schemas.booking import TutorScheduleAccept, BookingCreate


def test_tutor_acceptance_requires_a_valid_recurring_start_time():
    payload = TutorScheduleAccept(lesson_start_time="15:30")
    assert payload.lesson_start_time == "15:30"


@pytest.mark.parametrize("value", ["3pm", "25:00", "12:60", "12:00:00", ""])
def test_tutor_acceptance_rejects_invalid_time(value):
    with pytest.raises(ValidationError):
        TutorScheduleAccept(lesson_start_time=value)


def test_booking_start_date_does_not_have_to_be_one_of_the_selected_weekdays():
    payload = BookingCreate(
        start_at="2027-01-01T00:00:00+01:00",  # Friday
        duration_minutes=60,
        contract_months=1,
        preferred_lesson_days=["MON", "WED"],
    )
    assert payload.preferred_lesson_days == ["MON", "WED"]
