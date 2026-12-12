"""Operator console: see every business on a hosted PayFlow and look after their plans.

You (the person who runs the site) sign in with PAYFLOW_OPERATOR_PASSWORD (at least 12 characters). Off if it is not set.
PRIVACY: this shows who signed up, plan status and activity dates. It never shows anyone's sales, costs, customers or balances.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import secrets
import time

from sqlalchemy import func, select

from . import billing, tenancy
from .errors import BusinessError
from .models import BillingPayment, Setting, Txn, User

TTL = 8 * 3600
_SALT = secrets.token_hex(16)  # a restart signs everyone out of the console, which is fine
_fails: dict[str, list[float]] = {}


def enabled() -> bool:
    return tenancy.multi() and len(os.getenv("PAYFLOW_OPERATOR_PASSWORD", "")) >= 12


def _key() -> bytes:
    return hashlib.sha256((os.environ["PAYFLOW_OPERATOR_PASSWORD"] + _SALT).encode()).digest()


def login(password: str, ip: str) -> str:
    if not enabled():
        raise BusinessError("The operator console is not turned on.", "operator_off", 404)
    now = time.time()
    recent = [t for t in _fails.get(ip, []) if now - t < 900]
    if len(recent) >= 5:
        raise BusinessError("Too many tries. Please wait 15 minutes.", "locked", 429)
    if not hmac.compare_digest(hashlib.sha256((password or "").encode()).digest(), hashlib.sha256(os.environ["PAYFLOW_OPERATOR_PASSWORD"].encode()).digest()):
        _fails[ip] = recent + [now]
        raise BusinessError("That password is not right.", "bad_login", 401)
    _fails.pop(ip, None)
    exp = str(int(now) + TTL)
    return exp + "." + hmac.new(_key(), exp.encode(), hashlib.sha256).hexdigest()


def check(token: str | None) -> None:
    if not enabled():
        raise BusinessError("The operator console is not turned on.", "operator_off", 404)
    try:
        exp, sig = (token or "").split(".", 1)
        ok = exp.isdigit() and int(exp) > time.time() and hmac.compare_digest(sig, hmac.new(_key(), exp.encode(), hashlib.sha256).hexdigest())
    except ValueError:
        ok = False
    if not ok:
        raise BusinessError("Please sign in.", "unauthorized", 401)


def businesses() -> dict:
    rows = []
    for slug in tenancy.all_slugs():
        with tenancy.session_factory(slug)() as db:
            name = (db.get(Setting, "business").value if db.get(Setting, "business") else "") or slug
            st = billing.state(db)
            db.commit()
            paid = db.scalar(select(func.coalesce(func.sum(BillingPayment.amount_kobo), 0))) or 0
            rows.append({"slug": slug, "name": name, "status": st["status"], "ends": st["ends"], "days_left": st["days_left"], "paid_until": st["paid_until"],
                         "signed_up": (lambda d: d.date().isoformat() if d else None)(db.scalar(select(func.min(User.created_at)))),
                         "users": db.scalar(select(func.count(User.id))) or 0, "entries": db.scalar(select(func.count(Txn.id))) or 0,
                         "last_entry": (lambda d: d.isoformat() if d else None)(db.scalar(select(func.max(Txn.date)))), "paid_kobo": paid,
                         "auto_renew": bool(db.get(Setting, "billing.auto") and db.get(Setting, "billing.auto").value == "1")})
    rows.sort(key=lambda r: (r["status"] != "grace", r["status"] != "locked", r["days_left"]))
    by = {}
    for r in rows:
        by[r["status"]] = by.get(r["status"], 0) + 1
    return {"count": len(rows), "by_status": by, "paid_total_kobo": sum(r["paid_kobo"] for r in rows), "items": rows}
