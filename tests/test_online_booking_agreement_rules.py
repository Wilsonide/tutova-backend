import pytest
from pydantic import ValidationError

from app.domain.progress_logs.schemas.progress_log import ProgressLogCreate


def test_progress_log_accepts_valid_online_meeting_link():
    payload = ProgressLogCreate(
        message="The meeting link has changed for this month's lessons.",
        meeting_link="https://meet.google.com/abc-defg-hij",
    )
    assert payload.meeting_link == "https://meet.google.com/abc-defg-hij"


@pytest.mark.parametrize(
    "meeting_link",
    [
        "meet.google.com/abc-defg-hij",
        "javascript:alert(1)",
        "https://",
        "ftp://example.com/meeting",
    ],
)
def test_progress_log_rejects_invalid_meeting_links(meeting_link):
    with pytest.raises(ValidationError):
        ProgressLogCreate(
            message="Please use the updated lesson access link.",
            meeting_link=meeting_link,
        )


def test_progress_log_allows_no_meeting_link_for_regular_updates():
    payload = ProgressLogCreate(message="We completed the first lesson today.")
    assert payload.meeting_link is None
