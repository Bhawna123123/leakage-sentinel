import html
import os
import re
import smtplib
from email.message import EmailMessage
from dotenv import load_dotenv


def _markdown_to_email_html(md_text: str) -> str:
    """Converts basic Markdown (**bold**, * bullets, newlines) into clean HTML email markup."""
    escaped = html.escape(md_text)
    # Convert **bold** to <strong>bold</strong>
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)

    lines = escaped.splitlines()
    html_lines = []
    in_list = False

    for line in lines:
        stripped = line.strip()
        if stripped.startswith("* ") or stripped.startswith("- "):
            if not in_list:
                html_lines.append("<ul style='margin: 8px 0; padding-left: 20px;'>")
                in_list = True
            html_lines.append(f"<li style='margin-bottom: 4px;'>{stripped[2:]}</li>")
        else:
            if in_list:
                html_lines.append("</ul>")
                in_list = False
            if stripped == "":
                html_lines.append("<br>")
            else:
                html_lines.append(f"<p style='margin: 0 0 8px 0;'>{line}</p>")

    if in_list:
        html_lines.append("</ul>")

    body_html = "\n".join(html_lines)
    return f"""
    <html>
      <body style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; font-size: 14px; color: #1E293B; line-height: 1.55;">
        {body_html}
      </body>
    </html>
    """


def send_it_ticket_email(to_email: str, subject: str, body: str) -> tuple[bool, str]:
    """Sends a formatted HTML + plain-text IT security ticket email via SMTP TLS."""
    load_dotenv(override=True)

    smtp_host = os.environ.get("SMTP_HOST", "").strip()
    smtp_port = int(os.environ.get("SMTP_PORT", "587").strip() or "587")
    smtp_user = os.environ.get("SMTP_USER", "").strip()
    smtp_pass = os.environ.get("SMTP_PASS", "").strip().replace(" ", "")

    if not (smtp_host and smtp_user and smtp_pass):
        return False, "SMTP credentials missing in .env (SMTP_HOST, SMTP_USER, SMTP_PASS required for real email delivery)."

    try:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = smtp_user
        msg["To"] = to_email

        # Plain-text fallback (strip raw ** markers)
        clean_plain = body.replace("**", "")
        msg.set_content(clean_plain)

        # Rich HTML version with real bolding and bullet formatting
        msg.add_alternative(_markdown_to_email_html(body), subtype="html")

        with smtplib.SMTP(smtp_host, smtp_port, timeout=20) as server:
            server.ehlo()
            server.starttls()
            server.ehlo()
            server.login(smtp_user, smtp_pass)
            server.send_message(msg)

        return True, f"✅ Real IT ticket email sent via {smtp_host} to {to_email}."
    except Exception as e:
        return False, f"SMTP Delivery Failed: {e}"
