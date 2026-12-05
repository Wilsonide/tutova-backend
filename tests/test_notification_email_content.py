from app.core import email_service


def test_tutor_account_status_email_includes_admin_reason(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        email_service,
        "_send_email",
        lambda recipient, subject, body, html_body=None: captured.update(
            recipient=recipient, subject=subject, body=body
        ),
    )

    email_service.send_tutor_account_status_update(
        "tutor@example.test",
        "Ada Tutor",
        "SUSPENDED",
        "Safeguarding review requires a temporary account restriction.",
    )

    assert captured["recipient"] == "tutor@example.test"
    assert "suspended" in captured["subject"].lower()
    assert "Safeguarding review requires a temporary account restriction." in captured["body"]


def test_new_matching_request_email_contains_request_summary(monkeypatch):
    captured = {}
    monkeypatch.setattr(
        email_service,
        "_send_email",
        lambda recipient, subject, body, html_body=None: captured.update(
            recipient=recipient, subject=subject, body=body
        ),
    )

    email_service.send_new_matching_request_to_tutor(
        "tutor@example.test",
        "Ada Tutor",
        "request-123",
        "Mathematics",
        "IN_PERSON",
        "Aba",
        "Weekday evenings",
    )

    assert captured["recipient"] == "tutor@example.test"
    assert "Mathematics" in captured["body"]
    assert "Aba" in captured["body"]
    assert "request-123" in captured["body"]
