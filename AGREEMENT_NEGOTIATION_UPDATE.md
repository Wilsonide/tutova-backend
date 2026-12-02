# Agreement negotiation update

- Added a learner counterproposal endpoint: `POST /agreements/{agreement_id}/learner-counterproposal`.
- Added a tutor decision endpoint: `POST /agreements/{agreement_id}/tutor-decision` (`ACCEPT` or `CANCEL`).
- Tutors can accept a learner's counterproposal or submit another schedule proposal. Parents/learners can accept, counterpropose, or cancel.
- Either party can cancel while the agreement is awaiting either party's review. Cancellation closes the agreement and cancels the unpaid booking.
- Counterproposals update the booking's proposed first lesson and duration, preserve revision history, and notify the other party. Payment remains gated behind `SIGNED` status.
- Agreement scheduling inputs now use a date picker and explicit 12-hour hour/minute/AM-PM selectors. Time values are still sent to the API in the existing 24-hour `HH:mm` format and timestamps remain timezone-aware.
- Duration inputs retain an editable string while typing and validate the 30–240 minute range on submission.

No database migration is required; the existing agreement status, terms JSON and revision-history JSON are reused.
