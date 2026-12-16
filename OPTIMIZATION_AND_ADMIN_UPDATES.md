# Tutova backend optimization and admin updates

- Database connection pooling now uses LIFO connection reuse for PostgreSQL/Neon while preserving the existing configurable pool limits and SQLite compatibility.
- Tutor account status changes now send transactional background email notifications for suspension, deactivation, and reactivation. Notifications are queued only after the status transaction commits and only when the status actually changes.
- Existing tutor directory pagination, filtering, eager relationship loading, booking workflows, and business rules are preserved.

Validation performed:
- Python compileall completed successfully.
- Backend test suite: 34 passed.

## Administrator-triggered tutor onboarding reminders (December 2026)
- Added `POST /api/v1/admin/tutors/{user_id}/send-onboarding-reminder`.
- Requires the existing administrator role dependency, verifies the target is a tutor with an incomplete profile, records reminder count and timestamp in the existing `tutor_onboarding_reminders` table, and queues the existing email template as a background task.
- No schema migration is required. Existing scheduled reminder behaviour remains unchanged.
