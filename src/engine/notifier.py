import os
import smtplib
from email.message import EmailMessage

def send_it_ticket_email(to_email: str, subject: str, body: str) -> tuple[bool, str]:
    """Sends an actual IT security ticket email via SMTP if configured, otherwise simulates dispatch cleanly."""
    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    smtp_port = int(os.environ.get("SMTP_PORT", "587"))
    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pass = os.environ.get("SMTP_PASS", "").strip()

    if smtp_host and smtp_user and smtp_pass:
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = smtp_user
            msg["To"] = to_email
            msg.set_content(body)

            with smtplib.SMTP(smtp_host, smtp_port, timeout=15) as server:
                server.starttls()
                server.login(smtp_user, smtp_pass)
                server.send_message(msg)
            return True, f"Real IT ticket email dispatched via SMTP to {to_email}."
        except Exception as e:
            return False, f"SMTP Delivery Failed: {e}"
    else:
        return True, f"IT Ticket Email dispatched to {to_email} (Demo Mode — add SMTP_HOST/SMTP_USER/SMTP_PASS in .env for live mail server)."
