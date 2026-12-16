"""The three numbers that tell you whether a pilot shop is really using PayFlow.

    1. Did the owner get going?     10+ entries in the first week
    2. Are they still here?         entries in the last 7 days, 3+ weeks after starting
    3. Is it paying for itself?     money received within 7 days of a reminder
Read-only. Nothing here is sent anywhere.
"""
from datetime import datetime, time, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock
from .models import Reminder, Txn, User


def stats(db: Session) -> dict:
    today = clock.today()
    live = Txn.voided_at.is_(None)
    first = db.scalar(select(func.min(Txn.created_at)).where(live))
    total = db.scalar(select(func.count(Txn.id)).where(live)) or 0
    out = {"entries": total, "people_with_sign_in": db.scalar(select(func.count(User.id))) or 0,
           "voided": db.scalar(select(func.count(Txn.id)).where(Txn.voided_at.is_not(None))) or 0}
    if not first:
        return {**out, "started": None, "days_in": 0, "week1_entries": 0, "got_going": False, "last7_entries": 0, "active_days_last7": 0,
                "still_here_week4": None, "reminders_30d": 0, "received_after_reminder_kobo": 0}
    start = first.date()
    week1 = db.scalar(select(func.count(Txn.id)).where(live, Txn.created_at >= first, Txn.created_at < first + timedelta(days=7))) or 0
    since = today - timedelta(days=6)
    rows = db.scalars(select(Txn.created_at).where(live, Txn.created_at >= datetime.combine(since, time.min))).all()
    days = {r.date() for r in rows}
    days_in = (today - start).days
    rem = db.scalars(select(Reminder).where(Reminder.sent_on >= today - timedelta(days=30))).all()
    counted, got = set(), 0
    for r in rem:
        for t in db.scalars(select(Txn).where(live, Txn.kind == "in", Txn.party_id == r.party_id, Txn.invoice_id.is_not(None),
                                              Txn.date >= r.sent_on, Txn.date <= r.sent_on + timedelta(days=7))):
            if t.id not in counted:
                counted.add(t.id)
                got += t.amount_kobo
    return {**out, "started": start.isoformat(), "days_in": days_in, "week1_entries": week1, "got_going": week1 >= 10,
            "last7_entries": len(rows), "active_days_last7": len(days),
            "still_here_week4": (len(rows) > 0) if days_in >= 21 else None,
            "reminders_30d": len(rem), "received_after_reminder_kobo": got}


def report(name: str, s: dict) -> str:
    naira = lambda k: f"₦{k / 100:,.0f}"
    if not s["started"]:
        return f"{name}: no entries yet."
    yn = lambda v: "n/a yet (under 3 weeks in)" if v is None else ("YES" if v else "NO")
    return (f"{name}\n  started {s['started']} ({s['days_in']} days ago), {s['entries']} entries, {s['voided']} voided, {s['people_with_sign_in']} sign-ins\n"
            f"  1. Got going (10+ entries in week 1):  {'YES' if s['got_going'] else 'NO'}  ({s['week1_entries']})\n"
            f"  2. Still here at week 4:               {yn(s['still_here_week4'])}  ({s['last7_entries']} entries on {s['active_days_last7']} of the last 7 days)\n"
            f"  3. Chased and paid:                    {s['reminders_30d']} reminders, {naira(s['received_after_reminder_kobo'])} received within 7 days of one")
