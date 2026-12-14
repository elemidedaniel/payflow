"""Photo of a receipt -> a DRAFT money-out entry. Nothing is saved until a person checks it and taps Save.

The photo is sent to Groq's vision model (using the business's own Groq key from the Assistant settings) and is never stored by PayFlow.
The model only READS what is printed. Every figure is then checked in code: the total must be a sensible amount, the items are added up and compared
with the total, the date must be believable, and a likely duplicate is flagged. Anything doubtful is shown as a warning, not hidden.
The model name can change over time on Groq; set PAYFLOW_VISION_MODEL if the default stops working.
"""
from __future__ import annotations

import base64
import binascii
import json
import os
import re
from datetime import date, timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import assistant, clock, ledger, statements
from .errors import BusinessError
from .importer import clean_text, parse_money
from .models import Account, Category, Txn

MAX_BYTES = 3_500_000
MIME = {"image/jpeg": b"\xff\xd8\xff", "image/png": b"\x89PNG", "image/webp": b"RIFF"}
PROMPT = ("You read photos of shop receipts and invoices. Reply with ONE JSON object and nothing else: "
          '{"vendor": string or null, "date": "YYYY-MM-DD" or null, "total": number or null, "currency": "NGN" or the printed currency or null, '
          '"items": [{"name": string, "amount": number}]}. '
          "Use only what is printed. The total is the final amount paid. If something is unclear or missing use null. Never guess a number. Amounts are plain numbers without symbols.")


def model() -> str:
    return os.getenv("PAYFLOW_VISION_MODEL", "qwen/qwen3.8-27b")


def _call(key: str, mime: str, b64: str) -> str:
    """The one place a photo leaves the server (tests replace this)."""
    r = httpx.post(assistant.URL, headers={"Authorization": f"Bearer {key}"}, timeout=45,
                   json={"model": model(), "temperature": 0, "max_tokens": 700, "response_format": {"type": "json_object"},
                         "messages": [{"role": "user", "content": [{"type": "text", "text": PROMPT}, {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}}]}]})
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"] or ""


def _json(txt: str) -> dict:
    try:
        v = json.loads(txt)
    except ValueError:
        m = re.search(r"\{.*\}", txt, re.S)
        if not m:
            raise ValueError("no json")
        v = json.loads(m.group(0))
    if not isinstance(v, dict):
        raise ValueError("not an object")
    return v


def _check_image(b64: str, mime: str) -> None:
    if mime not in MIME:
        raise BusinessError("Use a JPEG, PNG or WebP photo.")
    try:
        raw = base64.b64decode(b64, validate=True)
    except (binascii.Error, ValueError):
        raise BusinessError("That photo could not be read.") from None
    if len(raw) > MAX_BYTES:
        raise BusinessError("That photo is too large. Take it again, or move closer.")
    if not raw.startswith(MIME[mime]) or (mime == "image/webp" and raw[8:12] != b"WEBP"):
        raise BusinessError("That does not look like a photo of the type you chose.")


def _take_call(db: Session) -> str:
    key = assistant._get(db, "assistant.groq_key")
    if not key:
        raise BusinessError("Add your Groq key under Assistant to scan receipts.", "no_key", 400)
    if assistant.ai_used_today(db) >= assistant.DAILY_AI_LIMIT:
        raise BusinessError("You have used today's AI allowance. Try again tomorrow, or type the entry.", "ai_limit", 429)
    assistant._put(db, "assistant.ai_day", clock.today().isoformat())
    assistant._put(db, "assistant.ai_n", str(assistant.ai_used_today(db) + 1))
    return key


def _naira_from(v) -> int | None:
    try:
        k = parse_money(v)
    except ValueError:
        return None
    return k if k else None


def scan(db: Session, b64: str, mime: str) -> dict:
    _check_image(b64, mime)
    key = _take_call(db)
    db.commit()                     # the allowance is used even if the read fails, so failures cannot be spammed
    try:
        data = _json(_call(key, mime, b64))
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        raise BusinessError("Groq rejected the key." if code in (401, 403) else "Groq could not read the photo right now. Try again, or type the entry.", "scan_failed", 502) from None
    except httpx.HTTPError:
        raise BusinessError("Could not reach Groq. Check the internet connection, or type the entry.", "scan_failed", 502) from None
    except (ValueError, KeyError, IndexError):
        raise BusinessError("The receipt could not be read. Try a clearer photo with the whole receipt in view.", "scan_unreadable", 422) from None

    warn: list[str] = []
    total = _naira_from(data.get("total"))
    items = []
    for it in (data.get("items") or [])[:40]:
        if isinstance(it, dict):
            a = _naira_from(it.get("amount"))
            nm = clean_text(it.get("name"), 60)
            if nm and a:
                items.append({"name": nm, "amount_kobo": a})
    s = sum(i["amount_kobo"] for i in items)
    if total is None and items:
        total = s
        warn.append("No total was printed clearly, so the items were added up. Check it.")
    if total is None:
        raise BusinessError("The total could not be read. Try a clearer photo, or type the entry.", "scan_unreadable", 422)
    if items and abs(s - total) > max(100, total // 100):
        warn.append(f"The items add up to ₦{s / 100:,.2f} but the total says ₦{total / 100:,.2f}. Check which is right.")
    cur = (str(data.get("currency") or "NGN")).strip().upper()
    if cur not in ("NGN", "N", "₦", "NAIRA", ""):
        warn.append(f"This receipt looks like it is in {cur[:10]}, not naira. The amount was not converted.")

    today = clock.today()
    d = None
    try:
        d = date.fromisoformat(str(data.get("date") or "")[:10])
    except ValueError:
        pass
    if d is None:
        d = today
        warn.append("The date was not clear, so today was used.")
    elif d > today:
        d = today
        warn.append("The receipt date is in the future, so today was used.")
    elif d < today - timedelta(days=366):
        warn.append("This receipt is more than a year old. Check the date.")

    vendor = clean_text(data.get("vendor"), 60)
    desc = " ".join([vendor] + [i["name"] for i in items])
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.active.is_(True)))}
    cid, _ = statements.guess_category("out", desc, cats, {c.name.lower(): c for c in cats.values()}, statements._learn(db)) if desc.strip() else (None, "")
    acct = next((a for a in db.scalars(select(Account).where(Account.active.is_(True)).order_by(Account.id)) if a.kind == "cash"), None) or db.scalar(select(Account).where(Account.active.is_(True)))
    dup = db.scalar(select(Txn.id).where(Txn.voided_at.is_(None), Txn.kind == "out", Txn.amount_kobo == total, Txn.date == d))
    if dup:
        warn.append("You already have a money-out entry for this amount on this date. Make sure this is not a repeat.")
    note = (f"Receipt: {vendor}" if vendor else "Receipt")[:200]
    return {"ok": True, "kind": "out", "amount_kobo": total, "date": d.isoformat(), "vendor": vendor, "note": note, "category_id": cid, "account_id": acct.id if acct else None,
            "items": items[:12], "warnings": warn, "model": model()}
