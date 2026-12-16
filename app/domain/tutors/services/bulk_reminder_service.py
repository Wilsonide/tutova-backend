"""Bounded-memory background delivery for administrator bulk tutor reminders."""

import asyncio
import logging

from app.core.config import settings
from app.core.email_service import (
    send_tutor_onboarding_reminder,
    send_tutor_verification_reminder,
)
from app.db.database import async_session_local
from app.domain.tutors.repositories.admin_tutor_repository import AdminTutorRepository

logger = logging.getLogger(__name__)
BATCH_SIZE = 200


async def process_bulk_tutor_reminders(reminder_type: str) -> None:
    """Read recipients in keyset batches and deliver without retaining the full directory."""
    onboarding_url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/tutor/onboarding"
    last_id = None

    while True:
        async with async_session_local() as db:
            repository = AdminTutorRepository(db)
            result = await db.execute(
                repository.reminder_recipients_query(
                    reminder_type=reminder_type, after_id=last_id, batch_size=BATCH_SIZE
                )
            )
            recipients = result.all()

        if not recipients:
            break

        # Keep email concurrency bounded; the email function is synchronous.
        semaphore = asyncio.Semaphore(10)

        async def deliver(recipient) -> None:
            async with semaphore:
                name = f"{recipient.first_name} {recipient.last_name}".strip()
                if reminder_type == "incomplete_profiles":
                    await asyncio.to_thread(
                        send_tutor_onboarding_reminder,
                        recipient.email, name, onboarding_url, 1,
                    )
                else:
                    await asyncio.to_thread(
                        send_tutor_verification_reminder,
                        recipient.email, name, onboarding_url, 1,
                    )

        results = await asyncio.gather(
            *(deliver(row) for row in recipients), return_exceptions=True
        )
        failures = sum(isinstance(result, Exception) for result in results)
        if failures:
            logger.error(
                "Bulk tutor reminder batch had %s/%s delivery failures (type=%s)",
                failures, len(recipients), reminder_type,
            )
        last_id = recipients[-1].id
