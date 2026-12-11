"""Subscriptions for hosted PayFlow (many businesses on one site). Off in single-business mode.

A business has a free trial, then pays through Paystack. If it stops paying it gets a grace period, then becomes
read-only: the books stay safe and can be viewed and downloaded, but nothing new can be recorded until it pays.
Money matters here, so: the amount is always decided by the server, a payment is only believed after asking Paystack
about it again, and a repeated message from Paystack can never extend a subscription twice.
"""
from __future__ import annotations

import calendar
import os
import re
import secrets
from datetime import date

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock, tenancy
from .errors import BusinessError
from .models import BillingPayment, Setting

API = "https://api.paystack.co"
REF = re.compile(r"^pf-([a-z0-9-]{3,30})-([0-9a-f]{12})$")


def price_kobo() -> int:
    return int(os.getenv("PAYFLOW_PRICE_KOBO", "500000"))  # NGN 5,000 a month unless you set it


def trial_days() -> int:
    return int(os.getenv("PAYFLOW_TRIAL_DAYS", "14"))


def grace_days() -> int:
    return int(os.getenv("PAYFLOW_GRACE_DAYS", "7"))


def secret_key() -> str:
    return os.getenv("PAYSTACK_SECRET_KEY", "").strip()


def plans() -> list[dict]:
    p = price_kobo()
    return [{"id": "monthly", "label": "1 month", "months": 1, "amount_kobo": p}, {"id": "yearly", "label": "12 months (2 months free)", "months": 12, "amount_kobo": p * 10}]


def enabled() -> bool:
    return tenancy.multi()


# ---------- settings ----------
def _get(db: Session, key: str) -> str:
    r = db.get(Setting, key)
    return r.value if r else ""


def _put(db: Session, key: str, value: str) -> None:
    r = db.get(Setting, key)
    if r:
        r.value = value
    else:
        db.add(Setting(key=key, value=value))


def add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, mo = d.year + m // 12, m % 12 + 1
    return date(y, mo, min(d.day, calendar.monthrange(y, mo)[1]))


def start_trial(db: Session) -> None:
    if not _get(db, "billing.trial_ends"):
        _put(db, "billing.trial_ends", date.fromordinal(clock.today().toordinal() + trial_days()).isoformat())


def state(db: Session) -> dict:
    if not enabled():
        return {"enabled": False, "status": "active"}
    start_trial(db)
    today = clock.today()
    trial = date.fromisoformat(_get(db, "billing.trial_ends"))
    paid = _get(db, "billing.paid_until")
    paid_until = date.fromisoformat(paid) if paid else None
    end = max(paid_until, trial) if paid_until else trial
    left = (end - today).days
    if left >= 0:
        status = "active" if paid_until and paid_until >= today and paid_until >= trial else "trial"
    elif -left <= grace_days():
        status = "grace"
    else:
        status = "locked"
    return {"enabled": True, "status": status, "days_left": left, "ends": end.isoformat(), "paid_until": paid_until.isoformat() if paid_until else None, "trial_ends": trial.isoformat(),
            "grace_days": grace_days(), "plans": plans(), "can_pay": bool(secret_key()), "email": _get(db, "billing.email")}


def is_locked(db: Session) -> bool:
    return enabled() and state(db)["status"] == "locked"


# ---------- recording a payment ----------
def _extend(db: Session, ref: str, amount: int, months: int, days: int, source: str, email: str) -> bool:
    if db.scalar(select(BillingPayment.id).where(BillingPayment.reference == ref)):
        return False  # already counted
    s = state(db)
    base = max(date.fromisoformat(s["ends"]), clock.today())
    new_end = add_months(base, months) if months else date.fromordinal(base.toordinal() + days)
    _put(db, "billing.paid_until", new_end.isoformat())
    db.add(BillingPayment(reference=ref, amount_kobo=amount, months=months, days=days, source=source, email=email[:120], paid_until=new_end))
    return True


def grant_days(db: Session, days: int, note: str = "manual") -> date:
    """Extend by hand (a bank transfer, a goodwill gift). Recorded like any payment."""
    if not 1 <= days <= 3660:
        raise BusinessError("Days must be between 1 and 3660.")
    _extend(db, f"manual-{secrets.token_hex(6)}", 0, 0, days, "manual", note)
    return date.fromisoformat(_get(db, "billing.paid_until"))


# ---------- Paystack ----------
def _paystack(method: str, path: str, body: dict | None = None) -> dict:
    key = secret_key()
    if not key:
        raise BusinessError("Online payment is not set up yet. Please contact support.", "billing_off", 503)
    try:
        r = httpx.request(method, API + path, headers={"Authorization": f"Bearer {key}"}, json=body, timeout=15)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as e:
        raise BusinessError("Paystack could not process that. Please try again.", "paystack", 502) from e
    except Exception as e:
        raise BusinessError("Could not reach Paystack. Please try again in a moment.", "paystack", 502) from e


def checkout(db: Session, slug: str, plan_id: str, email: str) -> str:
    plan = next((p for p in plans() if p["id"] == plan_id), None)
    if not plan:
        raise BusinessError("Choose a plan.")
    if not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email or "") or len(email) > 120:
        raise BusinessError("Enter a valid email address. Paystack sends your receipt there.")
    _put(db, "billing.email", email.strip())
    ref = f"pf-{slug}-{secrets.token_hex(6)}"
    res = _paystack("POST", "/transaction/initialize", {"email": email.strip(), "amount": plan["amount_kobo"], "currency": "NGN", "reference": ref,
                                                          "callback_url": f"https://{slug}.{tenancy.base_domain()}/", "metadata": {"slug": slug, "plan": plan["id"]}})
    url = (res.get("data") or {}).get("authorization_url")
    if not url:
        raise BusinessError("Paystack did not return a payment page. Please try again.", "paystack", 502)
    return url


def confirm(db: Session, reference: str, slug: str) -> dict:
    """Ask Paystack about this payment, and only then extend the subscription. Safe to call many times."""
    m = REF.match(reference or "")
    if not m or m.group(1) != slug:
        raise BusinessError("That payment does not belong to this business.", "bad_reference", 400)
    d = (_paystack("GET", f"/transaction/verify/{reference}").get("data") or {})
    if d.get("status") != "success":
        raise BusinessError("That payment has not completed. If money left your account, wait a minute and press Check payment again.", "not_paid", 402)
    if d.get("currency", "NGN") != "NGN" or ((d.get("metadata") or {}).get("slug") not in (None, slug)):
        raise BusinessError("That payment does not match this business.", "mismatch", 400)
    plan = next((p for p in plans() if p["amount_kobo"] == d.get("amount")), None)
    if not plan:
        raise BusinessError("That payment amount does not match a plan, so it was not applied. Please contact support with reference " + reference, "amount", 400)
    fresh = _extend(db, reference, plan["amount_kobo"], plan["months"], 0, "paystack", (d.get("customer") or {}).get("email", ""))
    return {"applied": fresh, **state(db)}


def reference_slug(reference: str) -> str | None:
    m = REF.match(reference or "")
    return m.group(1) if m else None


# ---------- webhook signature ----------
def verify_signature(raw: bytes, headers) -> bool:
    """Accept Paystack's newer timestamped signature (needs PAYSTACK_WEBHOOK_SECRET) or its older one made with the secret key."""
    import hashlib
    import hmac
    import time
    new, secret = headers.get("paystack-signature", ""), os.getenv("PAYSTACK_WEBHOOK_SECRET", "").strip()
    if new and secret:
        parts = dict(p.split("=", 1) for p in new.split(",") if "=" in p)
        t = parts.get("t", "")
        if t.isdigit() and abs(time.time() - int(t)) <= 300:
            want = hmac.new(secret.encode(), t.encode() + b"." + raw, hashlib.sha512).hexdigest()
            sigs = [v.split(":", 1)[-1] for k, v in (p.split("=", 1) for p in new.split(",") if "=" in p) if k == "v1"]
            if any(hmac.compare_digest(want, x) for x in sigs):
                return True
    old, key = headers.get("x-paystack-signature", ""), secret_key()
    if old and key:
        return hmac.compare_digest(hmac.new(key.encode(), raw, hashlib.sha512).hexdigest(), old)
    return False
