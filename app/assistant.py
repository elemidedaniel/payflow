"""The assistant. Agents look at the books, work out what needs doing, and put suggestions in an inbox.
Nothing is sent or changed until a person approves. Every number comes from code; the AI (Groq, optional)
may only reword a message, and its wording is thrown away if it drops or changes a fact."""
from __future__ import annotations

import json
import re
from datetime import timedelta

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import briefing, clock, collections, ledger, statements
from .models import Category, Proposal, Setting, Txn

AGENTS = {"collections": "Chase late payments", "bookkeeper": "Sort unsorted entries", "brief": "Morning brief"}
MODEL = "openai/gpt-oss-20b"
URL = "https://api.groq.com/openai/v1/chat/completions"
DAILY_AI_LIMIT = 120  # stays well inside Groq's free 1,000 requests a day
REMIND_GAP_DAYS = 3


# ---------- settings (stored in the settings table) ----------
def _get(db: Session, key: str, default: str = "") -> str:
    row = db.get(Setting, key)
    return row.value if row else default


def _put(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))


def agent_on(db: Session, agent: str) -> bool:
    return _get(db, f"assistant.{agent}", "on") == "on"


def key_hint(db: Session) -> str:
    k = _get(db, "assistant.groq_key")
    return f"…{k[-4:]}" if k else ""


def ai_used_today(db: Session) -> int:
    d, n = _get(db, "assistant.ai_day"), _get(db, "assistant.ai_n", "0")
    return int(n) if d == clock.today().isoformat() and n.isdigit() else 0


def settings_out(db: Session) -> dict:
    return {"agents": [{"id": a, "name": n, "on": agent_on(db, a)} for a, n in AGENTS.items()], "key_set": bool(_get(db, "assistant.groq_key")), "key_hint": key_hint(db),
            "ai_used": ai_used_today(db), "ai_limit": DAILY_AI_LIMIT, "last_run": _get(db, "assistant.last_run") or None}


def save_settings(db: Session, agents: dict[str, bool] | None, groq_key: str | None) -> None:
    for a, on in (agents or {}).items():
        if a in AGENTS:
            _put(db, f"assistant.{a}", "on" if on else "off")
    if groq_key is not None:
        _put(db, "assistant.groq_key", groq_key.strip())


# ---------- Groq (optional; every caller has a plain fallback) ----------
def _groq(key: str, system: str, user: str, max_tokens: int = 300) -> str:
    r = httpx.post(URL, headers={"Authorization": f"Bearer {key}"}, timeout=10,
                   json={"model": MODEL, "temperature": 0.3, "max_tokens": max_tokens, "reasoning_effort": "low", "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]})
    r.raise_for_status()
    return (r.json()["choices"][0]["message"]["content"] or "").strip()


def ask_ai(db: Session, system: str, user: str, max_tokens: int = 300) -> str | None:
    """One careful call, or None (no key, limit reached, Groq down). Callers must handle None."""
    key = _get(db, "assistant.groq_key")
    if not key or ai_used_today(db) >= DAILY_AI_LIMIT:
        return None
    _put(db, "assistant.ai_day", clock.today().isoformat())
    _put(db, "assistant.ai_n", str(ai_used_today(db) + 1))
    try:
        return _groq(key, system, user, max_tokens) or None
    except Exception:  # never let the AI break the books
        return None


def test_key(db: Session) -> tuple[bool, str]:
    key = _get(db, "assistant.groq_key")
    if not key:
        return False, "Add your Groq key first."
    try:
        _groq(key, "Reply with the single word: ok", "ping")
        return True, "Connected. The assistant can now polish its wording."
    except httpx.HTTPStatusError as e:
        return False, "Groq rejected that key." if e.response.status_code in (401, 403) else f"Groq answered with an error ({e.response.status_code}). Try again soon."
    except Exception:
        return False, "Could not reach Groq from here. Check the internet connection."


# ---------- wording ----------
def _naira(kobo: int) -> str:
    n = kobo / 100
    return f"₦{n:,.0f}" if n == int(n) else f"₦{n:,.2f}"


def chase_text(name: str, kobo: int, days: int, tone: str, business: str) -> str:
    n, amt, b = name.split(" ")[0], _naira(kobo), business or "our business"
    d = f"{days} day{'' if days == 1 else 's'}"
    if tone == "final":
        return f"Hello {n}, this is {b}. Your balance of {amt} is now {d} overdue. Please settle it today or call us so we can agree a plan. Thank you."
    if tone == "firm":
        return f"Hello {n}, {b} here. {amt} is {d} past due. Please pay this week or tell us when we should expect it. Thank you."
    return f"Hello {n}, a gentle reminder from {b}: {amt} was due a few days ago. Please let us know when you can pay. Thank you!"


def _facts_kept(text: str, must: list[str]) -> bool:
    flat = re.sub(r"[\s,]", "", text)
    return all(re.sub(r"[\s,]", "", m) in flat for m in must) and len(text) < 600 and "http" not in text.lower()


def polish_chase(db: Session, base: str, name: str, amt: str, days: int, tone: str) -> tuple[str, bool]:
    out = ask_ai(db, "You reword short WhatsApp debt reminders for a Nigerian small business. Keep it polite, plain and under 60 words. "
                     f"Keep the tone '{tone}'. You MUST keep the customer's first name, the exact amount and the number of days exactly as given. Never add new facts, promises, fees or threats. Reply with the message only.", base)
    if out and _facts_kept(out, [name.split(" ")[0], amt, str(days)]):
        return out, True
    return base, False


# ---------- agents ----------
def _add(db: Session, agent: str, kind: str, title: str, body: str, data: dict, dedupe: str, ai: bool) -> bool:
    if db.scalar(select(Proposal.id).where(Proposal.dedupe == dedupe)):
        return False
    db.add(Proposal(agent=agent, kind=kind, title=title, body=body, data=json.dumps(data), dedupe=dedupe, ai=ai))
    return True


def run_collections(db: Session) -> int:
    biz, today, made = _get(db, "business"), clock.today().isoformat(), 0
    for r in collections.queue(db)["items"]:
        if r["overdue_kobo"] <= 0:
            continue
        if r["days_since_reminder"] is not None and r["days_since_reminder"] < REMIND_GAP_DAYS:
            continue
        if db.scalar(select(Proposal.id).where(Proposal.kind == "chase", Proposal.status == "pending", Proposal.dedupe.like(f"chase:{r['party_id']}:%"))):
            continue  # already waiting for a decision
        base = chase_text(r["name"], r["overdue_kobo"], r["days_late"], r["tone"], biz)
        text, ai = polish_chase(db, base, r["name"], _naira(r["overdue_kobo"]), r["days_late"], r["tone"])
        made += _add(db, "collections", "chase", f"Remind {r['name']}", text, {"party_id": r["party_id"], "name": r["name"], "phone": r["phone"], "kobo": r["overdue_kobo"], "days_late": r["days_late"], "tone": r["tone"]},
                     f"chase:{r['party_id']}:{today}", ai)
    return made


def brief_text(d: dict) -> str:
    lines = [i["text"] + (f" ({_naira(i['kobo'])})" if i.get("kobo") else "") for i in d.get("attention", [])]
    return "; ".join(lines) if lines else "Nothing needs you today."


def run_brief(db: Session) -> int:
    d = briefing.digest(db)
    base = f"Cash on hand {_naira(d['cash_kobo'])}. {brief_text(d).rstrip('.')}."
    nums = [_naira(d["cash_kobo"])] + [_naira(i["kobo"]) for i in d.get("attention", []) if i.get("kobo")]
    out = ask_ai(db, "You turn a small business owner's daily facts into a warm 2 to 3 sentence good-morning note in plain English. "
                     "Use ONLY the facts given. Keep every amount exactly as written. Do not give advice that is not in the facts. Reply with the note only.", base)
    ai = bool(out and _facts_kept(out, nums))
    old = db.scalar(select(Proposal).where(Proposal.dedupe == f"brief:{clock.today().isoformat()}", Proposal.status == "pending"))
    if old:  # still unread today: keep it fresh instead of leaving yesterday's wording
        old.body, old.ai, old.data = (out if ai else base), ai, json.dumps({"items": d.get("attention", [])})
        return 0
    return int(_add(db, "brief", "brief", "Your morning brief", out if ai else base, {"items": d.get("attention", [])}, f"brief:{clock.today().isoformat()}", ai))


def _ai_sort(db: Session, lines: list[dict], cats: dict) -> dict[int, int]:
    """Ask the AI to pick a category for lines the rules could not place. Returns {txn_id: category_id}, validated."""
    if not lines:
        return {}
    listing = "\n".join(f"{c.id}: {c.name} ({'money in' if c.kind != 'expense' else 'money out'})" for c in cats.values())
    rows = "\n".join(f"{i}|{l['kind']}|{l['desc']}" for i, l in enumerate(lines))
    out = ask_ai(db, "You file small-business bookkeeping entries into the owner's categories. Reply with JSON only: {\"<line number>\": <category id>} using ONLY ids from the list. "
                     "Omit any line you are not fairly sure about. Never invent ids.", f"Categories:\n{listing}\n\nLines (number|in or out|description):\n{rows}", 600)
    m = re.search(r"\{.*\}", out or "", re.S)
    try:
        raw = json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}
    res = {}
    for k, v in raw.items():
        try:
            i, cid = int(k), int(v)
        except (TypeError, ValueError):
            continue
        if 0 <= i < len(lines) and cid in cats and cats[cid].kind in (("income", "owner") if lines[i]["kind"] == "in" else ("expense", "owner")):
            res[lines[i]["id"]] = cid
    return res


def run_bookkeeper(db: Session) -> int:
    rows = db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.category_id.is_(None), Txn.kind.in_(("in", "out")), Txn.invoice_id.is_(None), Txn.note != "").order_by(Txn.id.desc()).limit(40)).all()
    if not rows:
        return 0
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.active.is_(True)))}
    by_name, learn = {c.name.lower(): c for c in cats.values()}, statements._learn(db)
    found, left = [], []
    for t in rows:
        cid, src = statements.guess_category(t.kind, t.note, cats, by_name, learn)
        (found if cid else left).append({"id": t.id, "date": t.date.isoformat(), "desc": t.note[:80], "kind": t.kind, "amount_kobo": t.amount_kobo, "category_id": cid, "source": src})
    ai = _ai_sort(db, left, cats)
    for l in left:
        if l["id"] in ai:
            l["category_id"], l["source"] = ai[l["id"]], "ai"
            found.append(l)
    if not found:
        return 0
    for f in found:
        f["category"] = cats[f["category_id"]].name
    found.sort(key=lambda f: -f["id"])
    waiting = db.scalars(select(Proposal).where(Proposal.kind == "sort", Proposal.status == "pending")).all()
    if any({i["id"] for i in json.loads(w.data)["items"]} == {f["id"] for f in found} for w in waiting):
        return 0  # the same suggestion is already waiting
    for w in waiting:  # a newer list replaces older ones, so you never see the same entry twice
        w.status, w.decided_at = "skipped", clock.utcnow()
    n_ai = sum(1 for f in found if f["source"] == "ai")
    return int(_add(db, "bookkeeper", "sort", f"Sort {len(found)} {'entry' if len(found) == 1 else 'entries'}", f"{len(found)} unsorted {'entry' if len(found) == 1 else 'entries'}. I matched them from your past habits" + (f" and AI for {n_ai}." if n_ai else "."),
                    {"items": found}, f"sort:{clock.today().isoformat()}", bool(n_ai)))


def run(db: Session) -> dict:
    made = {}
    if agent_on(db, "bookkeeper"):
        made["bookkeeper"] = run_bookkeeper(db)
    if agent_on(db, "collections"):
        made["collections"] = run_collections(db)
    if agent_on(db, "brief"):
        made["brief"] = run_brief(db)
    _put(db, "assistant.last_run", clock.today().isoformat())
    expire_old(db)
    return made


def run_if_due(db: Session) -> None:
    if _get(db, "assistant.last_run") != clock.today().isoformat():
        run(db)


def expire_old(db: Session) -> None:
    cutoff = clock.utcnow() - timedelta(days=7)
    for p in db.scalars(select(Proposal).where(Proposal.status == "pending", Proposal.created_at < cutoff)):
        p.status, p.decided_at = "skipped", clock.utcnow()


# ---------- inbox ----------
def out(p: Proposal) -> dict:
    return {"id": p.id, "agent": p.agent, "kind": p.kind, "title": p.title, "body": p.body, "data": json.loads(p.data or "{}"), "status": p.status, "ai": p.ai, "at": p.created_at.isoformat() + "Z"}


def inbox(db: Session) -> dict:
    pend = db.scalars(select(Proposal).where(Proposal.status == "pending").order_by(Proposal.id.desc())).all()
    recent = db.scalars(select(Proposal).where(Proposal.status != "pending").order_by(Proposal.decided_at.desc()).limit(15)).all()
    pend = sorted(pend, key=lambda p: p.kind == "brief")
    return {"pending": [out(p) for p in pend], "recent": [out(p) for p in recent]}


def pending_count(db: Session) -> int:
    return db.scalar(select(func.count(Proposal.id)).where(Proposal.status == "pending")) or 0


def decide(db: Session, user, pid: int, action: str, skip_ids: list[int] | None = None) -> dict:
    """approve (does the one thing it proposed) or skip. Returns what the screen should do next."""
    from .errors import BusinessError
    from .security import audit
    p = db.get(Proposal, pid)
    if not p:
        raise BusinessError("That suggestion no longer exists.", "not_found", 404)
    if p.status != "pending":
        raise BusinessError("That suggestion was already handled.", "already_done", 409)
    res: dict = {"id": p.id}
    if action == "approve":
        if p.kind == "chase":
            d = json.loads(p.data)
            collections.log(db, user, d["party_id"], d["kobo"], "whatsapp")
            ph = re.sub(r"[^\d+]", "", d.get("phone") or "")
            ph = ("234" + ph[1:] if ph.startswith("0") else ph).replace("+", "")
            if ph:
                from urllib.parse import quote
                res["open"] = f"https://wa.me/{ph}?text={quote(p.body)}"
            audit(db, user.id, "assistant.chase", f"{d['name']} {d['kobo']}")
        if p.kind == "sort":
            n = 0
            for it in json.loads(p.data)["items"]:
                t = db.get(Txn, it["id"])
                if it["id"] in (skip_ids or []) or not t or t.voided_at or t.category_id is not None:
                    continue  # changed since the suggestion: leave it alone
                try:
                    ledger._check_category(db, it["category_id"], t.kind)
                except BusinessError:
                    continue
                t.category_id = it["category_id"]
                n += 1
            audit(db, user.id, "assistant.sort", f"{n} entries")
            res["sorted"] = n
        p.status = "done"
    else:
        p.status = "skipped"
    p.decided_at, p.decided_by = clock.utcnow(), user.id
    return res
