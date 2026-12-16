"""Customers pay an invoice online, with the BUSINESS'S OWN Paystack account (the money goes straight to them).

The customer opens a private link, PayFlow asks Paystack to start the payment, and the payment is only recorded after
PayFlow asks Paystack again and the status, currency, amount and invoice all match. Each payment counts once.
"""
from __future__ import annotations

import hashlib
import hmac
import os
import re
import secrets

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock, ledger
from .errors import BusinessError
from .models import Account, Invoice, OnlinePayment, PayLink, Setting, User

API = "https://api.paystack.co"
REF = re.compile(r"^pi-(\d+)-[0-9a-f]{12}$")
MIN_KOBO = 10_000  # Paystack cards need at least ₦100


def _get(db: Session, k: str, d: str = "") -> str:
    r = db.get(Setting, k)
    return r.value if r else d


def _put(db: Session, k: str, v: str) -> None:
    r = db.get(Setting, k)
    if r:
        r.value = v
    else:
        db.add(Setting(key=k, value=v))


PRACTICE_KEY = "sk_test_practice0000000000"
_PRACTICE: dict[str, dict] = {}


def practice() -> bool:
    """Practice mode exists only on the demo (PAYFLOW_DEMO=1): a pretend Paystack so the whole flow can be tried with no account and no real money."""
    return os.getenv("PAYFLOW_DEMO") == "1"


def key(db: Session) -> str:
    return _get(db, "pay.secret_key") or (PRACTICE_KEY if practice() else "")


def _practice_call(method: str, path: str, body: dict | None) -> dict:
    if method == "POST" and path == "/transaction/initialize":
        b = body or {}
        _PRACTICE[b["reference"]] = b
        return {"data": {"authorization_url": f"{b['callback_url']}?reference={b['reference']}&practice=1"}}
    ref = path.rsplit("/", 1)[-1]
    b = _PRACTICE.get(ref)
    if not b:
        return {"data": {"status": "failed"}}
    return {"data": {"status": "success", "amount": b["amount"], "currency": "NGN", "metadata": b.get("metadata") or {}, "customer": {"email": b["email"]}}}


def settings_out(db: Session) -> dict:
    k = key(db)
    acct = _account(db)
    return {"configured": bool(k), "mode": "practice" if k == PRACTICE_KEY else "test" if k.startswith("sk_test_") else "live" if k.startswith("sk_live_") else "", "hint": "" if k == PRACTICE_KEY else ("…" + k[-4:]) if k else "",
            "account_id": acct.id if acct else None}


def save_settings(db: Session, secret_key: str | None, account_id: int | None) -> None:
    if secret_key is not None:
        s = secret_key.strip()
        if s and not re.match(r"^sk_(test|live)_[A-Za-z0-9]{10,}$", s):
            raise BusinessError("That does not look like a Paystack secret key. It starts with sk_test_ or sk_live_.")
        _put(db, "pay.secret_key", s)
    if account_id is not None:
        a = db.get(Account, account_id)
        if not a or not a.active:
            raise BusinessError("Choose an account for online payments.")
        _put(db, "pay.account_id", str(account_id))


def _account(db: Session) -> Account | None:
    want = _get(db, "pay.account_id")
    a = db.get(Account, int(want)) if want.isdigit() else None
    if a and a.active:
        return a
    accts = db.scalars(select(Account).where(Account.active.is_(True)).order_by(Account.id)).all()
    return next((x for x in accts if x.kind == "bank"), accts[0] if accts else None)


def _call(db: Session, method: str, path: str, body: dict | None = None) -> dict:
    k = key(db)
    if not k:
        raise BusinessError("Online payment is not turned on for this business.", "pay_off", 503)
    if k == PRACTICE_KEY and practice():
        return _practice_call(method, path, body)
    try:
        r = httpx.request(method, API + path, headers={"Authorization": f"Bearer {k}"}, json=body, timeout=15)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        raise BusinessError("Could not reach Paystack. Please try again in a moment.", "paystack", 502) from e


def link_for(db: Session, invoice_id: int) -> str:
    inv = db.get(Invoice, invoice_id)
    if not inv or inv.voided_at or inv.kind != "receivable":
        raise BusinessError("Payment links are for customer invoices.")
    if not key(db):
        raise BusinessError("Add your Paystack key in Settings, then Connections, to get payment links.", "pay_off", 409)
    row = db.scalar(select(PayLink).where(PayLink.invoice_id == invoice_id))
    if not row:
        row = PayLink(invoice_id=invoice_id, token=secrets.token_urlsafe(16))
        db.add(row)
        db.flush()
    return row.token


def _by_token(db: Session, token: str) -> tuple[PayLink, Invoice]:
    row = db.scalar(select(PayLink).where(PayLink.token == (token or "")[:40]))
    inv = db.get(Invoice, row.invoice_id) if row else None
    if not row or not inv or inv.voided_at:
        raise BusinessError("This payment link is not valid.", "no_link", 404)
    return row, inv


def public_view(db: Session, token: str, business: str) -> dict:
    _, inv = _by_token(db, token)
    paid = ledger.paid_map(db, [inv.id]).get(inv.id, 0)
    v = ledger.invoice_view(inv, paid, clock.today())
    first = (inv.party.name.split() or [""])[0] if inv.party else ""
    return {"business": business, "number": inv.number, "customer": first, "total_kobo": inv.total_kobo, "open_kobo": v["open_kobo"], "due_date": v["due_date"],
            "status": v["status"], "can_pay": bool(key(db)) and v["open_kobo"] >= MIN_KOBO, "min_kobo": MIN_KOBO}


def start(db: Session, token: str, email: str, amount_kobo: int | None, callback: str) -> str:
    from .mailer import valid
    _, inv = _by_token(db, token)
    paid = ledger.paid_map(db, [inv.id]).get(inv.id, 0)
    open_ = ledger.invoice_view(inv, paid, clock.today())["open_kobo"]
    if open_ <= 0:
        raise BusinessError("This invoice is already paid. Thank you!", "paid", 409)
    if not valid(email or ""):
        raise BusinessError("Enter a valid email address. Paystack sends your receipt there.")
    amt = open_ if amount_kobo is None else int(amount_kobo)
    if amt < min(MIN_KOBO, open_) or amt > open_:
        raise BusinessError(f"Enter an amount between ₦{min(MIN_KOBO, open_) // 100:,} and ₦{open_ // 100:,}.")
    ref = f"pi-{inv.id}-{secrets.token_hex(6)}"
    res = _call(db, "POST", "/transaction/initialize", {"email": email.strip(), "amount": amt, "currency": "NGN", "reference": ref, "callback_url": callback,
                                                          "metadata": {"invoice_id": inv.id, "invoice": inv.number}})
    url = (res.get("data") or {}).get("authorization_url")
    if not url:
        raise BusinessError("Paystack did not return a payment page. Please try again.", "paystack", 502)
    return url


def confirm(db: Session, reference: str) -> dict:
    """Ask Paystack, and only then record. Safe to call many times (a repeat changes nothing)."""
    m = REF.match(reference or "")
    if not m:
        raise BusinessError("That payment reference is not valid.", "bad_reference", 400)
    inv = db.get(Invoice, int(m.group(1)))
    if not inv or inv.voided_at or inv.kind != "receivable":
        raise BusinessError("That payment does not match an invoice here.", "mismatch", 400)
    if db.scalar(select(OnlinePayment.id).where(OnlinePayment.reference == reference)):
        return {"applied": False, "invoice": inv.number}
    d = (_call(db, "GET", f"/transaction/verify/{reference}").get("data") or {})
    if d.get("status") != "success":
        raise BusinessError("That payment has not completed yet.", "not_paid", 402)
    md = d.get("metadata") or {}
    amt = d.get("amount")
    if d.get("currency", "NGN") != "NGN" or str(md.get("invoice_id")) != str(inv.id) or not isinstance(amt, int) or amt <= 0:
        raise BusinessError("That payment does not match this invoice, so it was not recorded.", "mismatch", 400)
    paid = ledger.paid_map(db, [inv.id]).get(inv.id, 0)
    open_ = ledger.invoice_view(inv, paid, clock.today())["open_kobo"]
    acct, owner = _account(db), db.scalar(select(User).where(User.role == "owner", User.active.is_(True)).order_by(User.id))
    if not acct or not owner:
        raise BusinessError("This business cannot record payments right now.", "setup", 409)
    take = min(amt, open_)  # a payment above the balance (invoice paid another way meanwhile) is never over-recorded
    if take > 0:
        ledger.settle(db, owner, party_id=inv.party_id, amount_kobo=take, account_id=acct.id, invoice_id=inv.id, note=f"Online payment {inv.number}")
    db.add(OnlinePayment(reference=reference, invoice_id=inv.id, amount_kobo=take, payer_email=((d.get("customer") or {}).get("email") or "")[:120]))
    return {"applied": take > 0, "invoice": inv.number, "amount_kobo": take, "extra_kobo": amt - take}


def verify_webhook(db: Session, raw: bytes, signature: str) -> bool:
    k = key(db)
    return bool(k and signature) and hmac.compare_digest(hmac.new(k.encode(), raw, hashlib.sha512).hexdigest(), signature)
