import pytest
from pydantic import ValidationError

from app.domain.authentication.models.user import UserStatus
from app.domain.tutors.schemas.admin_tutor import AdminTutorStatusUpdate


def test_suspension_requires_an_explanation():
    with pytest.raises(ValidationError):
        AdminTutorStatusUpdate(status=UserStatus.SUSPENDED)


def test_deactivation_accepts_a_reason():
    payload = AdminTutorStatusUpdate(
        status=UserStatus.INACTIVE,
        reason="Repeated violations of the tutor conduct policy.",
    )
    assert payload.reason == "Repeated violations of the tutor conduct policy."


def test_activation_does_not_require_a_reason():
    payload = AdminTutorStatusUpdate(status=UserStatus.ACTIVE)
    assert payload.reason is None
