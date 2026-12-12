"""Record a sale or cost by sending a WhatsApp message to the business's PayFlow number. Uses WhatsApp's Cloud API.

Approval first: the message becomes a DRAFT and nothing is saved until the sender replies YES. Only phone numbers an
owner has linked to a staff member are accepted, and every message must carry Meta's signature.
Off until WHATSAPP_VERIFY_TOKEN, WHATSAPP_APP_SECRET, WHATSAPP_TOKEN and WHATSAPP_PHONE_ID are set.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import time

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import assistant, capture, clock, ledger, security, tenancy
from .errors import BusinessError
from .models import Idempotency, Setting, User

log = logging.getLogger("payflow.whatsapp")
GRAPH = "https://graph.facebook.com/v21.0"
DRAFT_MINUTES = 30
YES, NO = {"yes", "y", "ok", "okay", "confirm", "save", "yes."}, {"no", "n", "cancel", "stop"}


def enabled() -> bool:
    return all(os.getenv(k) for k in ("WHATSAPP_VERIFY_TOKEN", "WHATSAPP_APP_SECRET", "WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID"))


def norm(phone: str) -> str:
    d = re.sub(r"\D", "", phone or "")
    if d.startswith("00"):
        d = d[2:]
    if d.startswith("0") and len(d) == 11:
        d = "234" + d[1:]
    return d


def _get(db: Session, k: str) -> str:
    r = db.get(Setting, k)
    return r.value if r else ""


def _put(db: Session, k: str, v: str) -> None:
    r = db.get(Setting, k)
    if r:
        r.value = v
    elif v != "":
        db.add(Setting(key=k, value=v))


def link(db: Session, user: User, phone: str) -> str:
    n = norm(phone)
    if not 10 <= len(n) <= 15:
        raise BusinessError("Enter the WhatsApp number with its country code, for example 0803 123 4567 or +234 803 123 4567.")
    if user.role not in ("owner", "manager", "cashier"):
        raise BusinessError("This kind of account cannot record entries.")
    _cache.pop(n, None)
    owner_of = _get(db, f"wa.phone.{n}")
    if owner_of and owner_of != str(user.id):
        raise BusinessError("That number is already linked to someone else.", "taken", 409)
    if tenancy.multi() and _elsewhere(n, tenancy_slug(db)):
        raise BusinessError("That number is already linked to another business.", "taken", 409)
    old = _get(db, f"wa.user.{user.id}")
    if old and old != n:
        db.query(Setting).filter(Setting.key == f"wa.phone.{old}").delete()
        _cache.pop(old, None)
    _put(db, f"wa.phone.{n}", str(user.id))
    _put(db, f"wa.user.{user.id}", n)
    _cache.pop(n, None)
    return n


def unlink(db: Session, user: User) -> None:
    n = _get(db, f"wa.user.{user.id}")
    if n:
        db.query(Setting).filter(Setting.key.in_([f"wa.phone.{n}", f"wa.user.{user.id}"])).delete(synchronize_session=False)
        _cache.pop(n, None)


def status(db: Session, user: User) -> dict:
    n = _get(db, f"wa.user.{user.id}")
    return {"enabled": enabled(), "linked": bool(n), "phone": ("…" + n[-4:]) if n else "", "business_number": os.getenv("WHATSAPP_DISPLAY_NUMBER", "")}


def tenancy_slug(db: Session) -> str:
    return db.info.get("tenant", "")


# ---- finding the business a number belongs to (hosted: look through the businesses; cached) ----
_cache: dict[str, tuple[float, str | None]] = {}


def _elsewhere(n: str, mine: str) -> bool:
    s = find_business(n)
    return s is not None and s != mine


def find_business(n: str) -> str | None:
    """Returns the business address, '' for a single-business install, or None if the number is not linked anywhere."""
    hit = _cache.get(n)
    if hit and time.time() - hit[0] < 60:
        return hit[1]
    found: str | None = None
    if not tenancy.multi():
        from .db import SessionLocal
        with SessionLocal() as db:
            found = "" if _get(db, f"wa.phone.{n}") else None
    else:
        for slug in tenancy.all_slugs():
            with tenancy.session_factory(slug)() as db:
                if _get(db, f"wa.phone.{n}"):
                    found = slug
                    break
    _cache[n] = (time.time(), found)
    return found


# ---- Meta's rules ----
def verify_signature(raw: bytes, header: str) -> bool:
    secret = os.getenv("WHATSAPP_APP_SECRET", "")
    if not secret or not header.startswith("sha256="):
        return False
    return hmac.compare_digest(hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest(), header[7:])


def verify_challenge(mode: str, token: str, challenge: str) -> str:
    want = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
    if mode == "subscribe" and want and hmac.compare_digest(token or "", want):
        return challenge
    raise BusinessError("Verification failed.", "forbidden", 403)


def messages(payload: dict) -> list[dict]:
    """The text messages in a webhook call: [{id, from, text}]. Anything else (images, voice, statuses) is ignored."""
    out = []
    for e in payload.get("entry") or []:
        for c in e.get("changes") or []:
            for m in (c.get("value") or {}).get("messages") or []:
                if m.get("type") == "text" and m.get("id") and m.get("from"):
                    out.append({"id": str(m["id"]), "from": norm(str(m["from"])), "text": str((m.get("text") or {}).get("body", ""))[:500]})
    return out


def send(to: str, text: str) -> None:
    """Reply to the person. Failure is logged and ignored: the saved books never depend on a reply getting through."""
    try:
        httpx.post(f"{GRAPH}/{os.environ['WHATSAPP_PHONE_ID']}/messages", headers={"Authorization": f"Bearer {os.environ['WHATSAPP_TOKEN']}"}, timeout=10,
                   json={"messaging_product": "whatsapp", "to": to, "type": "text", "text": {"body": text[:1500]}})
    except Exception:
        log.warning("WhatsApp reply could not be sent")


def _fmt(k: int) -> str:
    return f"₦{k / 100:,.2f}".replace(".00", "")


def handle(db: Session, msg: dict) -> str | None:
    """Work out what the message means for this business. Returns the reply text (or None for a message already handled)."""
    uid = _get(db, f"wa.phone.{msg['from']}")
    user = db.get(User, int(uid)) if uid.isdigit() else None
    if not user or not user.active:
        return None
    key = f"wa:{msg['id']}"[:64]
    if db.get(Idempotency, key):
        return None
    db.add(Idempotency(key=key, txn_id=0, user_id=user.id))
    caps = security.CAPS.get(user.role, set())
    if not ({"write", "till"} & caps):
        return "Your PayFlow account cannot record entries."
    t = msg["text"].strip()
    low = t.lower().strip(".! ")
    dk = f"wa.draft.{user.id}"
    if low in YES:
        raw = _get(db, dk)
        d = json.loads(raw) if raw else None
        if not d or time.time() - d["at"] > DRAFT_MINUTES * 60:
            _put(db, dk, "")
            db.query(Setting).filter(Setting.key == dk).delete()
            return "I have nothing waiting to save. Send the sale or cost again, for example: Sold 3 bags of rice to Ade, 150k"
        db.query(Setting).filter(Setting.key == dk).delete()
        x = d["draft"]
        if user.role == "cashier" and x["kind"] != "in":
            return "Cashiers can record sales only."
        try:
            tx = ledger.add_txn(db, user, kind=x["kind"], amount_kobo=x["amount_kobo"], account_id=x["account_id"], date_=clock.today() if not x.get("date") else __import__("datetime").date.fromisoformat(x["date"]),
                                category_id=x.get("category_id"), party_id=x.get("party_id"), note=x.get("note", ""))
        except BusinessError as e:
            return f"I could not save that: {e.message}"
        security.audit(db, user.id, "whatsapp.entry", f"{x['kind']} {x['amount_kobo']}")
        return f"Saved ✓ {'Sale' if x['kind'] == 'in' else 'Cost'} {_fmt(x['amount_kobo'])} (entry {tx.id})."
    if low in NO:
        db.query(Setting).filter(Setting.key == dk).delete()
        return "Cancelled. Nothing was saved."
    if low in ("cash", "balance") and "read" in caps:
        return f"Cash and bank today: {_fmt(sum(ledger.account_balances(db).values()))}."
    if low in ("owed", "who owes me") and "read" in caps:
        r = ledger.owed_totals(db, "receivable")
        return f"Customers owe you {_fmt(r['total'])}, of which {_fmt(r['overdue'])} is late."
    if low in ("help", "hi", "hello", "menu"):
        return "Send a sale or cost and I will make a draft, for example:\nSold 3 bags of rice to Ade, 150k\nPaid 20k for transport\nThen reply YES to save or NO to cancel.\nYou can also send: cash, owed."
    r = capture.read(db, t)
    if not r["ok"]:
        return "I could not save that yet: " + "; ".join(r["needs"] or ["I did not understand"]) + ". Try again with the amount and what it was for."
    if user.role == "cashier" and r["kind"] != "in":
        return "Cashiers can record sales only."
    _put(db, dk, json.dumps({"at": time.time(), "draft": {k: r.get(k) for k in ("kind", "amount_kobo", "account_id", "category_id", "party_id", "note", "date")}}))
    who = f" · {r['party_name']}" if r.get("party_name") else ""
    return f"Draft: {'Sale' if r['kind'] == 'in' else 'Cost'} {_fmt(r['amount_kobo'])}{who}. Reply YES to save or NO to cancel."
