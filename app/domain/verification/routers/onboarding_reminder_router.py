import hmac
from datetime import datetime, timedelta, timezone
import asyncio

from fastapi import APIRouter, Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.dependencies import DBSession
from app.core.email_service import send_tutor_onboarding_reminder
from app.core.config import settings
from app.domain.authentication.models.user import User, UserRole
from app.domain.verification.models.tutor_verification import TutorVerification
from app.domain.verification.models.tutor_onboarding_reminder import TutorOnboardingReminder

router = APIRouter(prefix="/internal/tasks", tags=["Internal Tasks"])


@router.post("/tutor-onboarding-reminders")
async def send_due_tutor_onboarding_reminders(
    db: DBSession,
    authorization: str | None = Header(default=None),
):
    secret = settings.CRON_SECRET.strip()
    if not secret or not authorization or not hmac.compare_digest(
        authorization.removeprefix("Bearer ").strip(), secret
    ):
        raise HTTPException(status_code=401, detail="Invalid task authorization.")

    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(days=2)
    tutors = list((await db.scalars(
        select(User).where(User.role == UserRole.TUTOR).order_by(User.created_at.asc())
    )).all())
    sent = 0
    for tutor in tutors:
        verification = await db.scalar(
            select(TutorVerification).where(TutorVerification.tutor_user_id == tutor.id)
        )
        if verification and (
            verification.submitted_at is not None
            or verification.status.value in {"PENDING_REVIEW", "APPROVED"}
        ):
            continue
        if tutor.created_at and tutor.created_at > cutoff:
            continue

        reminder = await db.scalar(
            select(TutorOnboardingReminder)
            .where(TutorOnboardingReminder.tutor_user_id == tutor.id)
            .with_for_update()
        )
        if reminder and reminder.last_sent_at and reminder.last_sent_at > cutoff:
            continue
        if reminder is None:
            reminder = TutorOnboardingReminder(tutor_user_id=tutor.id)
            db.add(reminder)
            await db.flush()

        await asyncio.to_thread(
            send_tutor_onboarding_reminder,
            tutor.email,
            f"{tutor.first_name} {tutor.last_name}".strip(),
            f"{settings.FRONTEND_BASE_URL.rstrip('/')}/tutor/onboarding",
            (reminder.reminder_count or 0) + 1,
        )
        reminder.reminder_count = (reminder.reminder_count or 0) + 1
        reminder.last_sent_at = now
        sent += 1
    await db.commit()
    return {"success": True, "emails_sent": sent, "checked_at": now.isoformat()}
