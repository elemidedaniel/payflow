"""Sending email. Off until PAYFLOW_SMTP_HOST and PAYFLOW_SMTP_FROM are set.

Safety: a business can send at most 30 emails a day, addresses are checked, and headers can never be injected
(the message is built with Python's EmailMessage, which refuses line breaks in headers).
"""
from __future__ import annotations

import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

from sqlalchemy.orm import Session

from . import clock
from .errors import BusinessError
from .models import Setting

DAILY_LIMIT = 30
_OK = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]{2,}$")


def configured() -> bool:
    return bool(os.getenv("PAYFLOW_SMTP_HOST") and os.getenv("PAYFLOW_SMTP_FROM"))


def valid(addr: str) -> bool:
    return bool(addr) and len(addr) <= 120 and bool(_OK.match(addr.strip()))


def _deliver(msg: EmailMessage) -> None:  # the one place that touches the network (tests replace it)
    host, port = os.environ["PAYFLOW_SMTP_HOST"], int(os.getenv("PAYFLOW_SMTP_PORT", "587"))
    user, pw = os.getenv("PAYFLOW_SMTP_USER", ""), os.getenv("PAYFLOW_SMTP_PASSWORD", "")
    ctx = ssl.create_default_context()
    if port == 465:
        s = smtplib.SMTP_SSL(host, port, timeout=15, context=ctx)
    else:
        s = smtplib.SMTP(host, port, timeout=15)
        if os.getenv("PAYFLOW_SMTP_TLS", "1") != "0":
            s.starttls(context=ctx)
    try:
        if user:
            s.login(user, pw)
        s.send_message(msg)
    finally:
        try:
            s.quit()
        except Exception:
            pass


def send(db: Session, to: str, subject: str, text: str, *, html: str | None = None, reply_to: str | None = None, from_name: str = "PayFlow") -> None:
    if not configured():
        raise BusinessError("Email is not set up on this PayFlow yet. Ask whoever runs it to add the email settings.", "email_off", 503)
    to = (to or "").strip()
    if not valid(to):
        raise BusinessError("Enter a valid email address.")
    key = f"mail.count.{clock.today().isoformat()}"
    row = db.get(Setting, key)
    n = int(row.value) if row else 0
    if n >= DAILY_LIMIT:
        raise BusinessError(f"You have reached today's limit of {DAILY_LIMIT} emails. Try again tomorrow.", "email_limit", 429)
    msg = EmailMessage()
    try:
        msg["From"] = formataddr((from_name[:60], os.environ["PAYFLOW_SMTP_FROM"]))
        msg["To"], msg["Subject"] = to, subject[:150]
        if reply_to and valid(reply_to):
            msg["Reply-To"] = reply_to
    except ValueError as e:
        raise BusinessError("That email could not be prepared.") from e
    msg.set_content(text)
    if html:
        msg.add_alternative(html, subtype="html")
    try:
        _deliver(msg)
    except Exception as e:
        raise BusinessError("The email could not be sent. Please try again in a moment.", "email_failed", 502) from e
    if row:
        row.value = str(n + 1)
    else:
        db.add(Setting(key=key, value="1"))


def send_system(to: str, subject: str, text: str) -> None:
    """A message from the person running PayFlow to themselves (alerts). Not counted against any business's daily limit."""
    if not configured():
        raise RuntimeError("email is not configured")
    if not valid(to):
        raise ValueError("alert address is not valid")
    msg = EmailMessage()
    msg["From"] = formataddr(("PayFlow alerts", os.environ["PAYFLOW_SMTP_FROM"]))
    msg["To"], msg["Subject"] = to.strip(), subject[:150]
    msg.set_content(text)
    _deliver(msg)
