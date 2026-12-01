import smtplib
from email.message import EmailMessage

from app.core.config import settings


def send_account_email(to_email: str, subject: str, link: str, action: str) -> None:
    if not settings.smtp_host:
        return
    try:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = settings.smtp_from_email
        message["To"] = to_email
        message.set_content(
            f"{action}\n\n"
            f"{link}\n\n"
            "This link expires shortly and can only be used once."
        )
        smtp = smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20)
        if settings.smtp_use_tls:
            smtp.starttls()
        if settings.smtp_username:
            password = settings.smtp_password.get_secret_value() if settings.smtp_password else None
            smtp.login(settings.smtp_username, password or "")
        smtp.send_message(message)
        smtp.quit()
    except (smtplib.SMTPException, OSError, TimeoutError):
        return
