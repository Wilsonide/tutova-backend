"""Transactional email helpers used by background tasks.

All transactional messages use one branded HTML shell with an inline Tutova
logo and a consistent support footer. Email delivery stays outside database
transactions.
"""
from __future__ import annotations

import base64
import html
import logging
import smtplib
from datetime import datetime, timezone, timedelta
from email.message import EmailMessage
from pathlib import Path

from app.core.config import settings

logger = logging.getLogger(__name__)
SUPPORT_EMAIL = "hello@tutova.ng"
LOGO_CID = "tutova-logo"
LOGO_PATH = Path(__file__).resolve().parents[1] / "assets" / "tutova-logo.png"

TEXT_EMAIL_FOOTER = (
    "\\n\\n---\\n"
    "This is an automated message from Tutova. Please do not reply to this email.\\n"
    f"For support or complaints, reach us at {SUPPORT_EMAIL}.\\n\\n"
    "The Tutova Team"
)
HTML_EMAIL_FOOTER = (
    '<hr style="border:0;border-top:1px solid #e5eaf0;margin:24px 0">'
    '<p style="font-size:13px;line-height:1.6;color:#64748b;margin:0">'
    '<strong>This is an automated message from Tutova. Please do not reply to this email.</strong><br>'
    'For support or complaints, reach us at '
    f'<a href="mailto:{SUPPORT_EMAIL}" style="color:#1769D2;text-decoration:none">{SUPPORT_EMAIL}</a>.'
    '</p><p style="font-size:13px;color:#64748b;margin:14px 0 0">The Tutova Team</p>'
)
LAGOS_TZ = timezone(timedelta(hours=1), name="WAT")


def _load_logo() -> bytes | None:
    try:
        return LOGO_PATH.read_bytes()
    except OSError:
        logger.warning("Tutova email logo is missing at %s.", LOGO_PATH)
        return None


def _html_email_document(content: str) -> str:
    """Wrap feature-specific HTML in the shared, mobile-friendly Tutova shell."""
    logo_markup = (
        f'<img src="cid:{LOGO_CID}" width="76" alt="Tutova" '
        'style="display:block;width:76px;height:auto;max-width:100%;margin:0 auto 8px">'
        if LOGO_PATH.is_file()
        else '<div style="font-size:30px;font-weight:700;letter-spacing:-1px;color:#fff">tutova<span style="color:#00A99A">.</span></div>'
    )
    return (
        '<!doctype html><html><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1"></head>'
        '<body style="margin:0;padding:24px 12px;background:#F7F9FC;'
        'font-family:Arial,Helvetica,sans-serif;color:#263445">'
        '<div style="max-width:600px;margin:0 auto;background:#fff;border:1px solid #e8edf4;'
        'border-radius:12px;overflow:hidden">'
        '<div style="background:#102A56;padding:22px 20px;text-align:center">'
        f'{logo_markup}'
        '<div style="font-size:22px;font-weight:700;letter-spacing:-.5px;color:#fff">'
        'tutova<span style="color:#00A99A">.</span></div>'
        '</div>'
        f'<div style="padding:28px 26px;line-height:1.65;font-size:15px">{content}</div>'
        '</div></body></html>'
    )


def _send_email(recipient: str, subject: str, body: str, html_body: str | None = None) -> None:
    if not recipient:
        return

    # Normalize legacy escaped line breaks and real newlines so both text and
    # HTML messages render consistently across providers.
    body = body.replace("\\n", "\n")
    footer = TEXT_EMAIL_FOOTER.replace("\\n", "\n")
    body = body.rstrip() + footer
    if html_body:
        lower_html = html_body.lower()
        if "</body>" in lower_html:
            closing_body = lower_html.rfind("</body>")
            html_body = html_body[:closing_body] + HTML_EMAIL_FOOTER + html_body[closing_body:]
        else:
            html_body += HTML_EMAIL_FOOTER
        # Existing feature templates become content inside the shared branded shell.
        # If a complete document was supplied, extract its body content first.
        lower_html = html_body.lower()
        body_start = lower_html.find("<body")
        if body_start >= 0:
            open_end = lower_html.find(">", body_start)
            close_start = lower_html.rfind("</body>")
            if open_end >= 0 and close_start > open_end:
                html_body = html_body[open_end + 1:close_start]
    else:
        message_body = body[:-len(footer)] if body.endswith(footer) else body
        escaped = html.escape(message_body).replace("\n", "<br>")
        html_body = (
            f'<p style="margin:0;white-space:normal">{escaped}</p>'
            + HTML_EMAIL_FOOTER
        )

    html_body = _html_email_document(html_body)
    logo_bytes = _load_logo()

    try:
        if settings.EMAIL_PROVIDER.upper() == "RESEND":
            if not settings.RESEND_API_KEY.strip():
                logger.warning("Tutova email skipped: Resend is not configured.")
                return
            import httpx

            payload = {
                "from": settings.RESEND_FROM_EMAIL,
                "to": [recipient],
                "subject": subject,
                "text": body,
                "html": html_body,
            }
            if logo_bytes:
                payload["attachments"] = [{
                    "filename": "tutova-logo.png",
                    "content": base64.b64encode(logo_bytes).decode("ascii"),
                    "content_type": "image/png",
                    "content_id": LOGO_CID,
                }]
            response = httpx.post(
                "https://api.resend.com/emails",
                headers={
                    "Authorization": f"Bearer {settings.RESEND_API_KEY}",
                    "Content-Type": "application/json",
                },
                json=payload,
                timeout=12.0,
            )
            if response.is_error:
                logger.error(
                    "Resend rejected a Tutova email (HTTP %s): %s",
                    response.status_code,
                    response.text[:1000],
                )
                return
            return

        if not settings.SMTP_HOST or not settings.SMTP_FROM_EMAIL:
            logger.warning("Tutova transactional email skipped: SMTP is not configured.")
            return
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = settings.SMTP_FROM_EMAIL
        message["To"] = recipient
        message.set_content(body)
        html_part = message.add_alternative(html_body, subtype="html")
        if logo_bytes:
            html_part.add_related(
                logo_bytes,
                maintype="image",
                subtype="png",
                cid=f"<{LOGO_CID}>",
                filename="tutova-logo.png",
            )
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as smtp:
            if settings.SMTP_USE_TLS:
                smtp.starttls()
            if settings.SMTP_USERNAME:
                smtp.login(settings.SMTP_USERNAME, settings.SMTP_PASSWORD)
            smtp.send_message(message)
    except Exception:
        # Email delivery is best-effort and must not roll back committed work.
        logger.exception("Unable to deliver Tutova transactional email.")


def _format_lagos_time(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(LAGOS_TZ).strftime("%A, %d %B %Y at %I:%M %p WAT")


def _frontend_url(path: str) -> str:
    return f"{settings.FRONTEND_BASE_URL.rstrip('/')}/{path.lstrip('/')}"


def send_booking_created_to_tutor(
    recipient: str,
    learner_name: str,
    booking_id: str,
    start_at: datetime,
    duration_minutes: int,
) -> None:
    _send_email(
        recipient,
        "A learner has booked a lesson on Tutova",
        (
            f"Hello,\\n\\n{learner_name} has completed payment and submitted a "
            "lesson booking for your review.\\n\\n"
            f"Requested lesson: {_format_lagos_time(start_at)}\\n"
            f"Duration: {duration_minutes} minutes\\n"
            f"Booking reference: {booking_id}\\n\\n"
            f"Sign in to review this booking: {_frontend_url('/lessons')}\\n\\n"
            "Please review the request and accept or decline it from your Tutova account.\\n\\n"
            "The Tutova Team"
        ),
    )


def send_booking_confirmation_to_learner(
    recipient: str,
    tutor_name: str,
    booking_id: str,
    start_at: datetime,
    duration_minutes: int,
) -> None:
    _send_email(
        recipient,
        "Your Tutova booking request has been submitted",
        (
            f"Hello,\\n\\nYour payment has been verified and your booking request "
            f"has been sent to {tutor_name}. The tutor still needs to review and "
            "respond to the booking.\\n\\n"
            f"Requested lesson: {_format_lagos_time(start_at)}\\n"
            f"Duration: {duration_minutes} minutes\\n"
            f"Booking reference: {booking_id}\\n\\n"
            f"Track the booking in your Tutova account: {_frontend_url('/lessons')}\\n\\n"
            "The Tutova Team"
        ),
    )


def send_tutor_request_response_to_learner(
    recipient: str,
    tutor_name: str,
    decision: str,
    request_id: str,
    message: str,
) -> None:
    accepted = decision == "ACCEPT"
    subject = (
        "A tutor is interested in your Tutova request"
        if accepted
        else "An update about your selected Tutova tutor"
    )
    _send_email(
        recipient,
        subject,
        (
            f"Hello,\\n\\n{tutor_name} "
            f"{'has responded positively to' if accepted else 'is unable to accept'} "
            f"your tutoring request.\\n\\n{message}\\n\\n"
            f"Request reference: {request_id}\\n"
            f"Review the update in your Tutova account: {_frontend_url('/requests')}\\n\\n"
            "The Tutova Team"
        ),
    )


def send_tutor_booking_response_to_learner(
    recipient: str,
    tutor_name: str,
    decision: str,
    booking_id: str,
    start_at: datetime,
) -> None:
    accepted = decision == "ACCEPT"
    _send_email(
        recipient,
        (
            "Your tutor accepted your Tutova booking"
            if accepted
            else "Your tutor declined your Tutova booking"
        ),
        (
            f"Hello,\\n\\n{tutor_name} "
            f"{'has accepted' if accepted else 'has declined'} your lesson booking.\\n\\n"
            f"Requested lesson: {_format_lagos_time(start_at)}\\n"
            f"Booking reference: {booking_id}\\n\\n"
            f"View the booking in your Tutova account: {_frontend_url('/lessons')}\\n\\n"
            "The Tutova Team"
        ),
    )


def send_tutor_verification_result(
    recipient: str,
    tutor_name: str,
    decision: str,
    review_notes: str | None = None,
) -> None:
    """Notify a tutor when an administrator approves or rejects verification."""
    approved = decision.upper() == "APPROVED"
    subject = (
        "Your Tutova tutor application has been approved"
        if approved else "An update on your Tutova tutor application"
    )
    if approved:
        message = (
            f"Hello {tutor_name},\\n\\n"
            "Good news — your tutor verification has been approved. "
            "Your profile is now eligible to appear to learners, subject to the "
            "usual account and safeguarding requirements.\\n\\n"
            f"Visit your tutor dashboard: {_frontend_url('/dashboard')}\\n\\n"
            "Thank you for choosing to teach with Tutova."
        )
    else:
        message = (
            f"Hello {tutor_name},\\n\\n"
            "We have reviewed your tutor application and unfortunately it was not approved.\\n\\n"
            f"Review feedback: {review_notes or 'Please contact Tutova support for further information.'}\\n\\n"
            f"Sign in to review your application: {_frontend_url('/tutor/onboarding')}\\n\\n"
            "If you need clarification or assistance, contact hello@tutova.ng."
        )
    _send_email(recipient, subject, message)


def send_tutor_onboarding_reminder(
    recipient: str,
    tutor_name: str,
    onboarding_url: str,
    reminder_number: int,
) -> None:
    subject = (
        "Complete your Tutova tutor onboarding"
        if reminder_number <= 1
        else "Reminder: your Tutova tutor onboarding is still incomplete"
    )
    _send_email(
        recipient,
        subject,
        (
            f"Hello {tutor_name},\\n\\n"
            "You have created a tutor account on Tutova. Please complete the "
            "onboarding and verification steps so your profile can be reviewed and "
            "made available to learners. The required profile information and documents "
            "must be submitted before verification can begin.\\n\\n"
            f"Continue your onboarding here: {onboarding_url}\\n\\n"
            "If you have already completed the process, you can ignore this message. "
            "For assistance, contact hello@tutova.ng."
        ),
    )



def send_tutor_verification_reminder(
    recipient: str,
    tutor_name: str,
    verification_url: str,
    reminder_number: int,
) -> None:
    """Remind a tutor with a complete profile to finish verification submission."""
    subject = (
        "Complete your Tutova tutor verification"
        if reminder_number <= 1
        else "Reminder: your Tutova verification is still incomplete"
    )
    _send_email(
        recipient,
        subject,
        (
            f"Hello {tutor_name or 'Tutor'},\\n\\n"
            "Your Tutova tutor profile is complete, but the verification process "
            "is still outstanding. Please sign in and submit any remaining "
            "identification documents and required verification information. "
            "Ensure that all documents are clear, valid and up to date.\\n\\n"
            f"Complete your verification here: {verification_url}\\n\\n"
            "Once submitted, our team will review your application and update "
            "your verification status. If you have already submitted everything, "
            "you can ignore this reminder.\\n\\n"
            "For assistance, contact hello@tutova.ng.\\n\\n"
            "The Tutova Team"
        ),
    )

def send_agreement_update_email(
    recipient: str,
    recipient_name: str,
    actor_name: str,
    event: str,
    agreement_id: str,
    terms: dict | None = None,
    notes: str | None = None,
) -> None:
    """Send a branded email whenever a tutoring schedule negotiation changes."""
    terms = terms or {}
    event = event.upper()
    if event == "PROPOSAL":
        subject = "Tutova: a tutoring schedule proposal needs your review"
        heading = f"{actor_name} has proposed or revised the tutoring schedule."
        action = "Please sign in to review the proposal. You can accept it or send a counterproposal."
    elif event == "COUNTERPROPOSAL":
        subject = "Tutova: a schedule counterproposal needs your review"
        heading = f"{actor_name} has sent a counterproposal for the tutoring schedule."
        action = "Please review the new terms. You can accept them or send another counterproposal."
    elif event == "AGREED":
        subject = "Tutova: your tutoring schedule has been agreed"
        heading = "Both parties have accepted the tutoring schedule."
        action = "The schedule is agreed. Sign in to continue to the next booking and payment step."
    elif event == "CANCELLED":
        subject = "Tutova: tutoring schedule negotiation cancelled"
        heading = f"{actor_name} cancelled the schedule negotiation."
        action = "The proposed tutoring arrangement is now closed. Sign in to view the booking details."
    else:
        subject = "Tutova: update to your tutoring schedule"
        heading = f"There is an update to your tutoring schedule from {actor_name}."
        action = "Sign in to your Tutova account to review the latest status."

    days = terms.get("lesson_days") or []
    day_text = ", ".join(str(day).title() for day in days) if days else "Not specified"
    first_date = terms.get("first_lesson_date") or ""
    first_time = terms.get("first_lesson_start_time") or ""
    recurring_start = terms.get("lesson_start_time") or ""
    recurring_end = terms.get("lesson_end_time") or ""
    duration = terms.get("duration_minutes")

    def _friendly_time(value: str) -> str:
        try:
            return datetime.strptime(value, "%H:%M").strftime("%I:%M %p").lstrip("0")
        except (TypeError, ValueError):
            return value

    try:
        first_date = datetime.strptime(first_date, "%Y-%m-%d").strftime("%A, %d %B %Y")
    except (TypeError, ValueError):
        pass
    first_time = _friendly_time(first_time)
    recurring_start = _friendly_time(recurring_start)
    recurring_end = _friendly_time(recurring_end)
    details = [
        f"First lesson: {first_date} at {first_time} WAT" if first_date or first_time else None,
        f"Recurring days: {day_text}",
        f"Recurring time: {recurring_start}–{recurring_end} WAT" if recurring_start or recurring_end else None,
        f"Lesson duration: {duration} minutes" if duration else None,
    ]
    details_text = "\n".join(item for item in details if item)
    notes_text = f"\n\nMessage: {notes}" if notes else ""
    _send_email(
        recipient,
        subject,
        (
            f"Hello {recipient_name or 'there'},\n\n{heading}\n\n{details_text}\n\n"
            f"{action}{notes_text}\n\nAgreement reference: {agreement_id}\n"
            f"Review your agreement: {_frontend_url('/agreements')}\n\nThe Tutova Team"
        ),
    )



def send_tutor_account_status_update(
    recipient: str,
    tutor_name: str,
    account_status: str,
    reason: str,
) -> None:
    """Notify a tutor when an administrator changes their account status."""
    normalized_status = account_status.upper()
    if normalized_status == "SUSPENDED":
        subject = "Important: your Tutova tutor account has been suspended"
        message = (
            "An administrator has suspended your Tutova tutor account. While this "
            "status remains in place, you cannot access tutor-only opportunities "
            "or receive new tutoring requests."
        )
    elif normalized_status == "INACTIVE":
        subject = "Important: your Tutova tutor account has been deactivated"
        message = (
            "An administrator has deactivated your Tutova tutor account. While this "
            "status remains in place, you cannot access tutor-only opportunities "
            "or receive new tutoring requests."
        )
    else:
        subject = "Your Tutova tutor account has been reactivated"
        message = (
            "An administrator has reactivated your Tutova tutor account. You can "
            "sign in and access tutor opportunities available to your account, "
            "subject to your verification status."
        )

    reason_text = f"\\n\\nReason provided by Tutova: {reason.strip()}" if reason.strip() else ""
    _send_email(
        recipient,
        subject,
        (
            f"Hello {tutor_name or 'Tutor'},\\n\\n"
            f"{message}{reason_text}\\n\\n"
            "If you need clarification, please contact hello@tutova.ng and include "
            "your registered email address.\\n\\n"
            "The Tutova Team"
        ),
    )




def send_tutor_status_change_to_learner(
    recipient: str,
    recipient_name: str,
    tutor_name: str,
    account_status: str,
    reason: str,
    contract_start: str,
    contract_end: str,
) -> None:
    """Notify a contracted parent or learner when their tutor is restricted."""
    normalized_status = account_status.upper()
    status_label = "suspended" if normalized_status == "SUSPENDED" else "deactivated"
    subject = f"Important Tutova update: {tutor_name}'s account has been {status_label}"
    reason_text = f"\n\nReason provided by Tutova: {reason.strip()}" if reason and reason.strip() else ""
    _send_email(
        recipient,
        subject,
        (
            f"Hello {recipient_name or 'there'},\n\n"
            f"We are writing to let you know that {tutor_name}, who is currently "
            f"contracted to provide tutoring through Tutova, has had their account "
            f"{status_label} by our administration team.\n\n"
            f"Your contract period is {contract_start} to {contract_end}. "
            "While this account status remains in place, the tutor cannot access "
            "Tutova's tutor services. Please do not arrange further lessons or "
            "payments outside the platform. Our team will contact you about the "
            "next steps for your existing arrangement.\n"
            f"{reason_text}\n\n"
            "If you need assistance, contact hello@tutova.ng.\n\n"
            "The Tutova Team"
        ),
    )

def send_new_matching_request_to_tutor(
    recipient: str,
    tutor_name: str,
    request_id: str,
    subject_name: str,
    tutoring_mode: str,
    location_name: str | None,
    preferred_schedule: str | None,
) -> None:
    """Notify a matched tutor about a new general tutoring opportunity."""
    mode_label = tutoring_mode.replace("_", " ").title()
    details = [
        f"Subject: {subject_name}",
        f"Teaching mode: {mode_label}",
        f"Location: {location_name or 'Online / not applicable'}",
        f"Preferred schedule: {preferred_schedule or 'To be discussed'}",
    ]
    _send_email(
        recipient,
        "A new tutoring request matches your Tutova profile",
        (
            f"Hello {tutor_name or 'Tutor'},\n\n"
            "A parent or adult learner has submitted a tutoring request that "
            "matches your registered subject, teaching mode and service area.\n\n"
            + "\n".join(details)
            + f"\n\nRequest reference: {request_id}\n"
            f"Review the request in your tutor dashboard: {_frontend_url('/requests')}\n\n"
            "Please review the request and respond only if you are available "
            "to discuss the proposed arrangement.\n\n"
            "The Tutova Team"
        ),
    )


def send_reopened_matching_request_to_tutor(
    recipient: str,
    tutor_name: str,
    request_id: str,
    subject_name: str,
    tutoring_mode: str,
    location_name: str | None,
    preferred_schedule: str | None,
) -> None:
    """Tell eligible tutors that a previously engaged general request is open again."""
    mode_label = tutoring_mode.replace("_", " ").title()
    _send_email(
        recipient,
        "Tutova update: a tutoring opportunity is open again",
        (
            f"Hello {tutor_name or 'Tutor'},\n\n"
            "A tutoring request that previously entered schedule discussions "
            "has become available again because the parties did not reach an agreement. "
            "The opportunity is open to eligible matched tutors.\n\n"
            f"Subject: {subject_name}\n"
            f"Teaching mode: {mode_label}\n"
            f"Location: {location_name or 'Online / not applicable'}\n"
            f"Preferred schedule: {preferred_schedule or 'To be discussed'}\n"
            f"Request reference: {request_id}\n\n"
            f"Review the opportunity in your tutor dashboard: {_frontend_url('/requests')}\n\n"
            "The Tutova Team"
        ),
    )
