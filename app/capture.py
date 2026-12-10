"""Turn a sentence like "Sold 3 bags of rice to Ade, 150k" into a DRAFT entry. Nothing is saved here.
The amount always comes from the words the person typed (never from AI); the AI may only help decide in-or-out."""
from __future__ import annotations

import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import assistant, clock, statements
from .models import Account, Category, Party

_AMT = re.compile(r"(?<![\w.])(?:₦|n(?=\d)|ngn\s*)?\s*(\d{1,3}(?:,\d{3})+|\d+(?:\.\d+)?)\s*(k|m|million|thousand|naira)?\b", re.I)
IN_WORDS = r"\b(sold|sale|sales|received|receive|got paid|collected|deposit(?:ed)?|paid me|earned|income)\b"
OUT_WORDS = r"\b(bought|buy|purchase[d]?|spent|spend|paid|pay|cost|bill|rent|salary|fuel|expense)\b"
CREDIT_WORDS = r"\b(on credit|owes me|owe me|owing|yet to pay|will pay later|credit sale)\b"


def amounts(text: str) -> list[int]:
    """Money amounts in kobo. A bare small number like the 3 in '3 bags' is NOT money."""
    out = []
    for m in _AMT.finditer(text):
        raw, suf, whole = m.group(1), (m.group(2) or "").lower(), m.group(0).strip().lower()
        n = float(raw.replace(",", "")) * {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}.get(suf, 1)
        marked = bool(suf) or "," in raw or whole.startswith(("₦", "n", "ngn"))
        if marked or n >= 1000:
            out.append(int(round(n * 100)))
    return out


def _first(name: str) -> str:
    m = re.match(r"[A-Za-z0-9]+", name.strip())
    return m.group(0) if m else ""


def read(db: Session, text: str) -> dict:
    t = text.strip()
    low = t.lower()
    amts = amounts(t)
    res: dict = {"text": t, "ok": False, "needs": [], "ai": False}
    if not amts:
        res["needs"].append("amount")
    elif len(set(amts)) > 1:
        res["needs"].append("which amount? I found " + ", ".join(assistant._naira(a) for a in sorted(set(amts))))
    if re.search(CREDIT_WORDS, low):
        res["hint"] = "This looks like a sale on credit. Use “On credit” on Home so the customer's balance is tracked."
    is_in, is_out = bool(re.search(IN_WORDS, low)), bool(re.search(OUT_WORDS, low))
    kind = "in" if is_in and not is_out else "out" if is_out and not is_in else None
    if kind is None and "sold" in low:
        kind = "in"
    if kind is None:
        ans = assistant.ask_ai(db, "Decide if a small-business note is money coming IN (a sale or payment received) or money going OUT (a purchase or expense). Reply with exactly one word: in, out, or unclear.", t, 5)
        if ans and ans.strip().lower().strip(".") in ("in", "out"):
            kind, res["ai"] = ans.strip().lower().strip("."), True
    if kind is None:
        res["needs"].append("whether money came in or went out")
    day = clock.today() - timedelta(days=1 if re.search(r"\byesterday\b", low) else 0)
    parties = [p for p in db.scalars(select(Party)) if len(p.name) >= 3]
    party = next((p for p in sorted(parties, key=lambda p: -len(p.name)) if re.search(rf"\b{re.escape(p.name.lower())}\b", low)), None) or \
        next((p for p in parties if len(_first(p.name)) >= 3 and re.search(rf"\b{re.escape(_first(p.name).lower())}\b", low)), None)
    cid = None
    if kind:
        cats = {c.id: c for c in db.scalars(select(Category).where(Category.active.is_(True)))}
        cid, _ = statements.guess_category(kind, t, cats, {c.name.lower(): c for c in cats.values()}, statements._learn(db))
    accts = db.scalars(select(Account).where(Account.active.is_(True)).order_by(Account.id)).all()
    acct = next((a for a in accts if a.kind == "cash"), accts[0] if accts else None)
    note = re.sub(r"\s+", " ", t)[:200]
    res.update({"kind": kind, "amount_kobo": amts[0] if len(set(amts)) == 1 else None, "date": day.isoformat(), "party_id": party.id if party else None, "party_name": party.name if party else None,
                "category_id": cid, "account_id": acct.id if acct else None, "note": note})
    res["ok"] = not res["needs"] and bool(acct)
    return res
