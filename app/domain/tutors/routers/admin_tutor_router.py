import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, status
from sqlalchemy import select

from app.core.dependencies import DBSession, RequireBookingAdmin
from app.domain.authentication.models.user import UserStatus
from app.domain.tutors.schemas.admin_tutor import (
    AdminTutorListResponse,
    AdminTutorResponse,
    AdminTutorStatusUpdate,
    BulkTutorReminderRequest,
)
from app.domain.tutors.services.admin_tutor_service import AdminTutorService
from app.domain.tutors.services.bulk_reminder_service import process_bulk_tutor_reminders

router = APIRouter(
    prefix="/admin/tutors",
    tags=["Admin - Tutors"],
)


@router.get(
    "",
    response_model=AdminTutorListResponse,
)
async def list_tutors(
    db: DBSession,
    admin: RequireBookingAdmin,
    page: Annotated[int, Query(ge=1)] = 1,
    profile_completion: Annotated[
        Literal["complete", "incomplete"] | None,
        Query(),
    ] = None,
    verification_completion: Annotated[
        Literal["complete", "incomplete"] | None,
        Query(),
    ] = None,
    per_page: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=150)] = None,
    account_status: Annotated[
        UserStatus | None,
        Query(alias="status"),
    ] = None,
):
    return await AdminTutorService(db).list_tutors(
        page=page,
        per_page=per_page,
        search=search,
        account_status=account_status,
        profile_completion=profile_completion,
        verification_completion=verification_completion,
    )


@router.post("/send-bulk-reminders", status_code=status.HTTP_202_ACCEPTED)
async def send_bulk_tutor_reminders(
    data: BulkTutorReminderRequest,
    db: DBSession,
    admin: RequireBookingAdmin,
    background_tasks: BackgroundTasks,
):
    """Schedule a bounded-memory bulk reminder job for the selected tutor queue."""
    repository = AdminTutorService(db).repository
    count = await db.scalar(repository.reminder_recipients_count_query(data.reminder_type)) or 0
    if count == 0:
        return {"success": True, "queued": 0, "message": "No eligible tutors with email addresses were found."}

    background_tasks.add_task(process_bulk_tutor_reminders, data.reminder_type)
    return {
        "success": True,
        "queued": count,
        "message": f"Bulk reminder processing started for {count} tutor(s).",
    }


@router.get(
    "/{user_id}",
    response_model=AdminTutorResponse,
)
async def get_tutor(
    user_id: uuid.UUID,
    db: DBSession,
    admin: RequireBookingAdmin,
):
    return await AdminTutorService(db).get_tutor(user_id)


@router.patch(
    "/{user_id}/status",
    response_model=AdminTutorResponse,
)
async def update_tutor_status(
    user_id: uuid.UUID,
    data: AdminTutorStatusUpdate,
    db: DBSession,
    admin: RequireBookingAdmin,
    background_tasks: BackgroundTasks,
):
    service = AdminTutorService(db)
    previous = await service.get_tutor(user_id)
    result = await service.update_tutor_status(
        user_id=user_id,
        new_status=data.status,
        reason=data.reason,
    )

    await db.commit()

    if (
        previous.status != result.status
    ):
        from app.core.email_service import send_tutor_account_status_update

        background_tasks.add_task(
            send_tutor_account_status_update,
            result.email,
            f"{result.first_name} {result.last_name}".strip(),
            result.status.value,
            data.reason or "",
        )

    return result


@router.post(
    "/{user_id}/send-onboarding-reminder",
    status_code=status.HTTP_202_ACCEPTED,
)
async def send_onboarding_reminder(
    user_id: uuid.UUID,
    db: DBSession,
    admin: RequireBookingAdmin,
    background_tasks: BackgroundTasks,
):
    """Send an administrator-triggered reminder to a tutor with an incomplete profile."""
    from datetime import datetime, timezone
    from app.domain.authentication.models.user import User, UserRole
    from app.domain.tutors.models.tutor_profile import TutorProfile
    from app.domain.verification.models.tutor_onboarding_reminder import TutorOnboardingReminder
    from app.core.config import settings
    from app.core.email_service import send_tutor_onboarding_reminder

    tutor = await db.scalar(
        select(User).where(User.id == user_id, User.role == UserRole.TUTOR)
    )
    if tutor is None:
        raise HTTPException(status_code=404, detail="Tutor account not found.")

    profile = await db.scalar(
        select(TutorProfile).where(TutorProfile.user_id == tutor.id)
    )
    missing_fields = AdminTutorService._missing_profile_fields(profile)
    if not missing_fields:
        raise HTTPException(status_code=409, detail="This tutor's profile is already complete.")
    if not tutor.email:
        raise HTTPException(status_code=409, detail="This tutor does not have an email address.")

    reminder = await db.scalar(
        select(TutorOnboardingReminder)
        .where(TutorOnboardingReminder.tutor_user_id == tutor.id)
        .with_for_update()
    )
    if reminder is None:
        reminder = TutorOnboardingReminder(tutor_user_id=tutor.id)
        db.add(reminder)
        await db.flush()

    reminder.reminder_count = (reminder.reminder_count or 0) + 1
    reminder.last_sent_at = datetime.now(timezone.utc)
    await db.commit()

    background_tasks.add_task(
        send_tutor_onboarding_reminder,
        tutor.email,
        f"{tutor.first_name} {tutor.last_name}".strip(),
        f"{settings.FRONTEND_BASE_URL.rstrip('/')}/tutor/onboarding",
        reminder.reminder_count,
    )
    return {"success": True, "message": "Onboarding reminder queued for delivery."}
