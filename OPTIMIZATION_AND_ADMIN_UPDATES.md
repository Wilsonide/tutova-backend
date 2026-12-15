# Tutova backend optimization and admin updates

- Database connection pooling now uses LIFO connection reuse for PostgreSQL/Neon while preserving the existing configurable pool limits and SQLite compatibility.
- Tutor account status changes now send transactional background email notifications for suspension, deactivation, and reactivation. Notifications are queued only after the status transaction commits and only when the status actually changes.
- Existing tutor directory pagination, filtering, eager relationship loading, booking workflows, and business rules are preserved.

Validation performed:
- Python compileall completed successfully.
- Backend test suite: 34 passed.
