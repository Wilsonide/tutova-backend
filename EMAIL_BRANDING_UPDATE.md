# Tutova branded transactional email update

## Changes
- Added the supplied Tutova symbol as an optimized transparent PNG at `app/assets/tutova-logo.png`.
- Updated `app/core/email_service.py` to wrap every transactional email in a shared responsive HTML layout using Tutova navy/teal branding.
- Embedded the logo inline using a CID attachment for Resend (`content_id`) and SMTP (`Content-ID` MIME related part), so email clients do not need to fetch the logo from a remote URL.
- Plain-text versions remain available for clients that do not render HTML.
- Preserved the automated no-reply notice and `hello@tutova.ng` support/complaints footer.
- Existing feature-specific HTML (such as email verification and password reset) is retained inside the shared shell.
- Referee messages and booking messages sent through `_send_email` receive the same branded layout.

## Configuration
The existing default sender remains:
`Tutova No Reply <no-reply@contact.tutova.ng>`

Production Vercel environment variables should continue to include:
- `EMAIL_PROVIDER=RESEND`
- `RESEND_FROM_EMAIL=Tutova No Reply <no-reply@contact.tutova.ng>`
- `RESEND_API_KEY=<your Resend API key>`

`contact.tutova.ng` must be verified in Resend. `hello@tutova.ng` remains the public support address.

## Validation
- Python source compilation passed (`compileall`).
- Verified logo asset, CID markup, Resend attachment payload, SMTP inline MIME attachment, sender default, and support footer.
- Live delivery/rendering against the user's Resend account was not possible from this environment; test by sending to Gmail and Outlook after deployment.
