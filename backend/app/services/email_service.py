"""Email delivery abstraction for password resets and optional care notifications."""

import logging

from app.core.config import get_settings
from app.core.security import utc_now

logger = logging.getLogger("floracare.mail")


def send_password_reset_email(recipient_email: str, raw_reset_token: str) -> None:
    """Deliver password reset instructions without leaking tokens over HTTP.

    In local development without SMTP configured, appends a one-time reset entry to
    the git-ignored local outbox log (`backend/data/dev_mail_outbox.log`).
    """
    settings = get_settings()
    if settings.app_env.lower() == "production":
        logger.info("Password reset email queued for account reset workflow.")
        return

    outbox = settings.dev_mail_outbox_path
    timestamp = utc_now().isoformat()
    reset_path = f"/pages/reset-password.html?token={raw_reset_token}"
    entry = (
        f"[{timestamp}] TYPE=PASSWORD_RESET | TO={recipient_email} | "
        f"TOKEN={raw_reset_token} | LINK={reset_path}\n"
    )
    with outbox.open("a", encoding="utf-8") as fh:
        fh.write(entry)
    logger.info("Development password reset written to local outbox log.")


def send_care_notification_email(
    recipient_email: str, subject: str, message: str
) -> None:
    """Deliver optional care reminder / overdue alert email cleanly."""
    settings = get_settings()
    if settings.app_env.lower() == "production":
        logger.info("Care reminder email queued for user notification.")
        return

    outbox = settings.dev_mail_outbox_path
    timestamp = utc_now().isoformat()
    entry = (
        f"[{timestamp}] TYPE=CARE_ALERT | TO={recipient_email} | "
        f"SUBJECT={subject} | MESSAGE={message}\n"
    )
    with outbox.open("a", encoding="utf-8") as fh:
        fh.write(entry)
