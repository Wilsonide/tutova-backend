# Payment resume and booking confirmation adjustment

## Behaviour

- Accepting the tutoring agreement leaves the booking in `PENDING_CONFIRMATION`.
- A booking transitions to `CONFIRMED` only after Paystack verification succeeds and the payment is persisted as `PAID`.
- The legacy confirmation endpoint also refuses to confirm a booking without a verified `PAID` payment.
- A pending payment attempt is reused when the learner returns to checkout; the backend returns its existing checkout URL or reinitializes it using the same persisted reference if no URL was saved.
- A failed attempt remains in payment history. A retry creates a new payment attempt/reference, preserving the previous record.
- Meet-and-greet scheduling requires a verified paid payment.
- Unpaid `PENDING_CONFIRMATION` and `PENDING_TUTOR_CONFIRMATION` records remain in Requests/Agreements and are excluded from the active Lessons workspace.

## Frontend

- If the learner returns to an agreement with a previous `PENDING` or `FAILED` payment, Proceed to Payment redirects to `/payments?resume=<payment-id>`.
- The Payments page highlights that record and provides Resume Payment or Try Payment Again.
- The Paystack callback's pending/failed state links to the Payments page.

## Database

No schema change or Alembic migration is required. Existing payment records are retained.
