# Tutova booking flow update

## Updated flow

1. Parent/adult learner creates a booking request with a contract start date, contract duration (1 or 2 months), lesson duration, and preferred recurring days.
2. The backend calculates `period_end = period_start + 30 * duration_months` days. The contract start date does not have to be one of the selected lesson days.
3. Tutor reviews the agreement. If the preferred days work, the tutor supplies a recurring lesson start time; the first lesson date is the next selected day on or after the contract start date. The parent's selected lesson duration determines the end time.
4. Alternatively, the tutor submits a counterproposal with alternative days and recurring start/end times. The parent/adult learner must accept it.
5. The learner's acceptance changes the agreement to `SIGNED` and the booking to `CONFIRMED`.
6. Checkout is allowed only for a confirmed booking whose agreement is `SIGNED`. The existing monthly pricing, commission snapshots, Paystack flow, payouts, and refunds remain in place.
7. After payment activates the monthly arrangement, the tutor can schedule the meet-and-greet and provide one active meeting URL.
8. Both participants can post a meeting URL in progress logs. Each update replaces `LessonBooking.meeting_link`; progress-log entries retain the change history.

## API changes

- `POST /api/v1/agreements/{agreement_id}/tutor-accept` now requires `{ "lesson_start_time": "HH:MM" }`.
- `POST /api/v1/agreements/{agreement_id}/tutor-request-changes` remains the tutor counterproposal endpoint.
- `POST /api/v1/agreements/{agreement_id}/learner-decision` remains the parent/learner approval endpoint.
- `POST /api/v1/payments/bookings/{booking_id}/initialize` enforces both signed agreement and confirmed booking before checkout.
- `POST /api/v1/agreements/{agreement_id}/meet-and-greet` requires the monthly arrangement to be paid/active.
- `POST /api/v1/progress-logs/requests/{request_id}` accepts a meeting link from either authorized participant; the active booking link is replaced and the progress log retains the submitted link.

## Database

No new migration is included. The arrangement's `preferred_lesson_days` and `meet_greet_at` columns are already represented in the supplied project's model and existing migration. The new recurring schedule values are stored in the existing agreement `terms` JSON field.

## Validation run

- Backend: `python -m compileall -q app`
- Backend tests: `PYTHONPATH=. pytest -q` (22 passed)
- Frontend: `npx tsc --noEmit`
