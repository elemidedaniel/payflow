"""Live bank feed through Mono (https://mono.co). The owner uses their OWN Mono keys.

A feed never writes to the books by itself: pulled transactions go through the same review screen as an uploaded
statement (duplicates flagged, categories guessed, the owner ticks what to import).
Endpoints follow Mono's v2 docs but could not be tested against Mono's live servers from where this was built.
"""
from __future__ import annotations

import csv
import io
import json
import re
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock
from .errors import BusinessError
from .models import Account, Setting

API = "https://api.withmono.com"
MAX_PAGES = 10


def _get(db: Session, k: str) -> str:
    r = db.get(Setting, k)
    return r.value if r else ""


def _put(db: Session, k: str, v: str) -> None:
    r = db.get(Setting, k)
    if r:
        r.value = v
    else:
        db.add(Setting(key=k, value=v))


def _del(db: Session, k: str) -> None:
    db.query(Setting).filter(Setting.key == k).delete()


def settings_out(db: Session) -> dict:
    sec = _get(db, "feed.mono.secret")
    links = []
    for a in db.scalars(select(Account).where(Account.active.is_(True)).order_by(Account.id)):
        raw = _get(db, f"feed.link.{a.id}")
        if raw:
            j = json.loads(raw)
            links.append({"account_id": a.id, "name": a.name, "institution": j.get("institution", ""), "linked_on": j.get("linked_on"), "last_pull": j.get("last_pull")})
    return {"configured": bool(sec and _get(db, "feed.mono.public")), "public_key": _get(db, "feed.mono.public"), "secret_hint": ("…" + sec[-4:]) if sec else "", "links": links}


def save_settings(db: Session, public_key: str | None, secret_key: str | None) -> None:
    for val, k, pat in ((public_key, "feed.mono.public", r"^[A-Za-z0-9_\-]{10,120}$"), (secret_key, "feed.mono.secret", r"^[A-Za-z0-9_\-]{10,160}$")):
        if val is None:
            continue
        v = val.strip()
        if v and not re.match(pat, v):
            raise BusinessError("That key does not look right. Copy it again from your Mono dashboard.")
        _put(db, k, v)


def _call(db: Session, method: str, path: str, body: dict | None = None, params: dict | None = None) -> dict:
    sec = _get(db, "feed.mono.secret")
    if not sec:
        raise BusinessError("Add your Mono keys first.", "feed_off", 409)
    try:
        r = httpx.request(method, API + path, headers={"mono-sec-key": sec, "accept": "application/json"}, json=body, params=params, timeout=20)
        r.raise_for_status()
        return r.json()
    except httpx.HTTPStatusError as e:
        raise BusinessError("Mono could not do that. Check your keys, or reconnect the bank.", "mono", 502) from e
    except Exception as e:
        raise BusinessError("Could not reach Mono. Please try again in a moment.", "mono", 502) from e


def link(db: Session, code: str, account_id: int) -> dict:
    a = db.get(Account, account_id)
    if not a or not a.active:
        raise BusinessError("Choose which PayFlow account this bank belongs to.")
    if not re.match(r"^[A-Za-z0-9_\-]{6,200}$", code or ""):
        raise BusinessError("That bank connection code is not valid.")
    res = _call(db, "POST", "/v2/accounts/auth", {"code": code})
    mono_id = (res.get("data") or {}).get("id")
    if not mono_id:
        raise BusinessError("Mono did not return an account. Please try connecting again.", "mono", 502)
    inst = ""
    try:
        info = (_call(db, "GET", f"/v2/accounts/{mono_id}").get("data") or {})
        inst = str(((info.get("account") or info).get("institution") or {}).get("name", ""))[:60]
    except BusinessError:
        pass
    _put(db, f"feed.link.{account_id}", json.dumps({"mono_id": mono_id, "institution": inst, "linked_on": clock.today().isoformat()}))
    return {"institution": inst}


def unlink(db: Session, account_id: int) -> None:
    _del(db, f"feed.link.{account_id}")


def pull_csv(db: Session, account_id: int, days: int = 30) -> str:
    """Bank transactions of the last `days` days as the same CSV the statement importer reads."""
    raw = _get(db, f"feed.link.{account_id}")
    if not raw:
        raise BusinessError("That account is not connected to a bank yet.", "not_linked", 409)
    j = json.loads(raw)
    days = max(1, min(int(days), 90))
    end = clock.today()
    start = end - timedelta(days=days)
    rows = []
    for page in range(1, MAX_PAGES + 1):
        res = _call(db, "GET", f"/v2/accounts/{j['mono_id']}/transactions", params={"start": start.strftime("%d-%m-%Y"), "end": end.strftime("%d-%m-%Y"), "paginate": "true", "page": page})
        data = res.get("data") or []
        rows += data
        total = (res.get("meta") or {}).get("total")
        if not data or (isinstance(total, int) and len(rows) >= total):
            break
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(["Date", "Description", "Debit", "Credit"])
    for t in rows:
        amt = t.get("amount")
        if not isinstance(amt, int) or amt <= 0:
            continue
        money = f"{amt // 100}.{amt % 100:02d}"
        w.writerow([str(t.get("date", ""))[:10], str(t.get("narration", ""))[:200].replace("\n", " "), money if t.get("type") == "debit" else "", money if t.get("type") == "credit" else ""])
    j["last_pull"] = clock.today().isoformat()
    _put(db, f"feed.link.{account_id}", json.dumps(j))
    return out.getvalue()
