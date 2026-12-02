# Tutova agreement negotiation email notifications

Transactional email notifications are sent for schedule-negotiation events using the
existing `app.core.email_service` provider configuration (Resend or SMTP).

## Notification flow

- Tutor submits the first schedule proposal: email the learner/parent.
- Tutor revises or counterproposes: email the learner/parent.
- Learner/parent submits a counterproposal: email the tutor.
- Either party accepts and the agreement becomes `SIGNED`: email both parties.
- Either party cancels the open negotiation: email both parties.

Proposal emails include the first lesson date/time, recurring days, recurring time,
lesson duration, agreement reference, and a link to the agreements area. Dates are
formatted for readability and times use the 12-hour AM/PM format in WAT.

Emails are sent after the database commit in a worker thread. Delivery is best-effort:
an email-provider outage does not roll back a saved proposal, acceptance, or cancellation.
The existing Resend/SMTP environment configuration must be valid for delivery.

No database migration or frontend change is required for this addition.
