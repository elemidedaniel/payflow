"""Who to chase first. Ranks customers by how much is late and for how long, and remembers who was already nudged."""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock, ledger
from .models import Party, Reminder


def tone(days_late: int) -> str:
    return "friendly" if days_late <= 7 else "firm" if days_late <= 30 else "final"


def queue(db: Session) -> dict:
    today = clock.today()
    parties = {p.id: p for p in db.scalars(select(Party))}
    last: dict[int, date] = {}
    for r in db.scalars(select(Reminder).order_by(Reminder.sent_on)):
        last[r.party_id] = r.sent_on
    agg: dict[int, dict] = defaultdict(lambda: {"open_kobo": 0, "overdue_kobo": 0, "days_late": 0, "invoices": 0, "late_invoices": 0})
    for v in ledger.open_invoices(db, "receivable"):
        a = agg[v["party_id"]]
        a["open_kobo"] += v["open_kobo"]
        a["invoices"] += 1
        if v["status"] == "overdue":
            a["overdue_kobo"] += v["open_kobo"]
            a["late_invoices"] += 1
            a["days_late"] = max(a["days_late"], v["days_overdue"])
    rows = []
    for pid, a in agg.items():
        p = parties.get(pid)
        if not p:
            continue
        lr = last.get(pid)
        rows.append({"party_id": pid, "name": p.name, "phone": p.phone or "", **a, "tone": tone(a["days_late"]) if a["overdue_kobo"] else "heads-up",
                     "last_reminded": lr.isoformat() if lr else None, "days_since_reminder": (today - lr).days if lr else None})
    rows.sort(key=lambda r: (-(r["overdue_kobo"] > 0), -r["overdue_kobo"] * (1 + r["days_late"] / 30), -r["open_kobo"]))
    late = [r for r in rows if r["overdue_kobo"] > 0]
    return {"items": rows, "summary": {"late_kobo": sum(r["overdue_kobo"] for r in late), "late_count": len(late),
                                       "never_reminded": sum(1 for r in late if r["last_reminded"] is None),
                                       "recently_reminded": sum(1 for r in late if r["days_since_reminder"] is not None and r["days_since_reminder"] < 3)}}


def log(db: Session, user, party_id: int, amount_kobo: int, channel: str) -> Reminder:
    r = Reminder(party_id=party_id, sent_on=clock.today(), channel=channel[:12], amount_kobo=amount_kobo, created_by=user.id)
    db.add(r)
    db.flush()
    return r
