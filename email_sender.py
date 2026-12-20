import os
import re
import smtplib
import ssl
from email.message import EmailMessage

from config import required


def send(subject, body, attachments, *, to=None):
    password = required("SMTP_PASSWORD")
    recipients = [address.strip() for address in (to or required("EMAIL_TO")).split(",")]
    if any(not re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>.]+(?:\.[^\s@,;<>.]+)+", address)
           for address in recipients):
        raise ValueError("EMAIL_TO contains an invalid email address")
    message = EmailMessage()
    message["From"] = required("SMTP_USER")
    message["To"] = ", ".join(recipients)
    message["Subject"] = subject
    message.set_content(body)
    for path in attachments:
        kind = ("image", "png") if path.suffix == ".png" else (
            "application", "vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        message.add_attachment(path.read_bytes(), maintype=kind[0], subtype=kind[1], filename=path.name)
    host = os.getenv("SMTP_HOST") or "smtp.gmail.com"
    port = int(os.getenv("SMTP_PORT") or "465")
    context = ssl.create_default_context()
    client = smtplib.SMTP_SSL(host, port, timeout=45, context=context) if port == 465 else (
        smtplib.SMTP(host, port, timeout=45))
    with client:
        if port != 465:
            client.starttls(context=context)
        client.login(required("SMTP_USER"), password)
        if client.send_message(message):
            raise RuntimeError("recipient refused")
