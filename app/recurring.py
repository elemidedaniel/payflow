from __future__ import annotations

import calendar
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock, ledger, reports
from .errors import BusinessError
from .models import Account, Category, Recurring

FREQ = {"weekly": 0, "monthly": 1, "quarterly": 3, "yearly": 12}


def advance(r: Recurring, frm: date) -> date:
    if r.frequency == "weekly":
        return frm + timedelta(days=7)
    first = date(frm.year, frm.month, 1)
    nxt = reports.add_months(first, FREQ[r.frequency])
    return date(nxt.year, nxt.month, min(r.anchor_day, calendar.monthrange(nxt.year, nxt.month)[1]))


def view(r: Recurring, today: date | None = None) -> dict:
    today = today or clock.today()
    d = (r.next_date - today).days
    return {"id": r.id, "name": r.name, "amount_kobo": r.amount_kobo, "category_id": r.category_id, "account_id": r.account_id, "party_id": r.party_id,
            "frequency": r.frequency, "next_date": r.next_date.isoformat(), "days_until": d, "status": "overdue" if d < 0 else "soon" if d <= 7 else "later",
            "last_paid_on": r.last_paid_on.isoformat() if r.last_paid_on else None, "active": r.active}


def active(db: Session) -> list[Recurring]:
    return list(db.scalars(select(Recurring).where(Recurring.active.is_(True)).order_by(Recurring.next_date, Recurring.id)))


def due_within(db: Session, days: int) -> list[dict]:
    t = clock.today()
    return [view(r, t) for r in active(db) if r.next_date <= t + timedelta(days=days)]


def _check(db: Session, name: str, amount: int, freq: str, category_id, account_id):
    if not name.strip():
        raise BusinessError("Give this cost a name, like Shop rent.")
    if freq not in FREQ:
        raise BusinessError("Choose how often it comes round.")
    ledger.kobo(amount)
    if category_id:
        c = db.get(Category, category_id)
        if not c or c.kind not in ("expense", "owner"):
            raise BusinessError("Choose a cost category.")
    if account_id and not db.get(Account, account_id):
        raise BusinessError("That account does not exist.")


def create(db: Session, user, *, name, amount_kobo, frequency, next_date, category_id=None, account_id=None, party_id=None) -> Recurring:
    _check(db, name, amount_kobo, frequency, category_id, account_id)
    r = Recurring(name=name.strip()[:80], amount_kobo=amount_kobo, frequency=frequency, next_date=next_date, anchor_day=next_date.day, category_id=category_id, account_id=account_id, party_id=party_id)
    db.add(r)
    db.flush()
    ledger.audit(db, user.id, "recurring.add", f"#{r.id} {r.name}")
    return r


def pay(db: Session, user, r: Recurring, *, account_id: int, amount_kobo: int | None = None, on: date | None = None):
    t = ledger.add_txn(db, user, kind="out", amount_kobo=amount_kobo or r.amount_kobo, account_id=account_id, date_=on or clock.today(), category_id=r.category_id, party_id=r.party_id, note=f"{r.name} (repeating)")
    r.last_paid_on = on or clock.today()
    r.next_date = advance(r, r.next_date)
    ledger.audit(db, user.id, "recurring.pay", f"#{r.id} txn {t.id}")
    return t
