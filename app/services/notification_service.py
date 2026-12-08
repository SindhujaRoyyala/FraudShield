"""Customer alerts: in-app notifications, optionally mirrored to e-mail (SMTP)."""
import logging
import smtplib
import threading
from email.message import EmailMessage

from flask import current_app

from ..extensions import db
from ..models import AuditLog, Notification

log = logging.getLogger(__name__)


def smtp_configured(config=None) -> bool:
    config = config or current_app.config
    return bool(config.get("SMTP_HOST") and config.get("SMTP_FROM"))


def _send_email(app, notification_id: int, recipient: str, subject: str, body: str) -> None:
    config = app.config
    message = EmailMessage()
    message["From"] = config["SMTP_FROM"]
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(body)
    status = "sent"
    try:
        with smtplib.SMTP(config["SMTP_HOST"], config["SMTP_PORT"], timeout=10) as server:
            server.starttls()
            if config["SMTP_USERNAME"]:
                server.login(config["SMTP_USERNAME"], config["SMTP_PASSWORD"])
            server.send_message(message)
    except (OSError, smtplib.SMTPException):
        log.exception("E-mail delivery failed for notification %s", notification_id)
        status = "failed"
    with app.app_context():
        Notification.query.filter_by(id=notification_id).update({"email_status": status})
        db.session.commit()


def notify(user, kind: str, title: str, body: str, transaction=None, email_body: str | None = None):
    """Create an in-app notification; also e-mail it when SMTP is configured.

    ``email_body`` lets the caller send different text by e-mail (used when the
    OTP must travel out-of-band and stay out of the in-app inbox).
    """
    notification = Notification(
        user_id=user.id,
        transaction_id=transaction.id if transaction else None,
        kind=kind,
        title=title,
        body=body,
    )
    db.session.add(notification)
    db.session.flush()
    if smtp_configured() and not user.is_simulated:
        notification.email_status = "queued"
        app = current_app._get_current_object()
        threading.Thread(
            target=_send_email,
            args=(app, notification.id, user.email, f"FraudShield · {title}", email_body or body),
            daemon=True,
        ).start()
    return notification


def audit(action: str, detail: str, level: str = "info", actor=None) -> None:
    db.session.add(
        AuditLog(action=action, detail=detail[:300], level=level, actor_id=actor.id if actor else None)
    )
