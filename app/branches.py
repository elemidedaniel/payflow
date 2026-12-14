"""Branches: shops, stalls or locations under one business.

A branch is a label on entries. A person can be tied to a branch (everything they record is stamped with it, and they cannot pick
another). An owner or manager who is not tied to one can choose a branch on each entry. Reports can then be filtered or compared.
Stock and cash accounts stay business-wide: branches do not have their own stock counts.
"""
from __future__ import annotations

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import reports
from .errors import BusinessError
from .models import Branch, Invoice, Txn, User
from .security import audit


def listing(db: Session, include_inactive: bool = False) -> list[dict]:
    q = select(Branch).order_by(Branch.name)
    if not include_inactive:
        q = q.where(Branch.active.is_(True))
    people = dict(db.execute(select(User.branch_id, func.count(User.id)).where(User.branch_id.is_not(None), User.active.is_(True)).group_by(User.branch_id)).all())
    return [{"id": b.id, "name": b.name, "active": b.active, "people": people.get(b.id, 0)} for b in db.scalars(q)]


def save(db: Session, user, bid: int | None, name: str) -> Branch:
    name = " ".join((name or "").split())[:60]
    if len(name) < 2:
        raise BusinessError("Give the branch a name (at least 2 letters).")
    clash = select(Branch).where(func.lower(Branch.name) == name.lower(), Branch.active.is_(True), Branch.id != (bid or 0))
    if db.scalar(clash):
        raise BusinessError("You already have a branch with that name.")
    if bid:
        b = db.get(Branch, bid)
        if not b:
            raise BusinessError("Branch not found.", status=404)
        b.name = name
    else:
        b = Branch(name=name)
        db.add(b)
        db.flush()
    audit(db, user.id, "branch.edit" if bid else "branch.add", name)
    return b


def retire(db: Session, user, bid: int) -> None:
    b = db.get(Branch, bid)
    if not b or not b.active:
        raise BusinessError("Branch not found.", status=404)
    b.active = False
    for u in db.scalars(select(User).where(User.branch_id == bid)):   # nobody stays tied to a closed branch
        u.branch_id = None
    audit(db, user.id, "branch.close", b.name)


def assign(db: Session, owner, uid: int, bid: int | None) -> None:
    u = db.get(User, uid)
    if not u:
        raise BusinessError("Person not found.", status=404)
    if bid:
        b = db.get(Branch, bid)
        if not b or not b.active:
            raise BusinessError("That branch does not exist.")
    u.branch_id = bid or None
    audit(db, owner.id, "branch.assign", f"{u.username} → {bid or 'none'}")


def compare(db: Session, start: date, end: date) -> dict:
    """Income, costs and profit for each branch, plus entries with no branch. The rows add up to the whole-business figures."""
    rows = []
    for b in listing(db, include_inactive=True):
        p = reports.pnl(db, start, end, b["id"])
        n = (db.scalar(select(func.count(Txn.id)).where(Txn.voided_at.is_(None), Txn.branch_id == b["id"], Txn.date >= start, Txn.date <= end)) or 0)
        if b["active"] or p["income_kobo"] or p["cost_kobo"] or n:
            rows.append({"id": b["id"], "name": b["name"] + ("" if b["active"] else " (closed)"), "income_kobo": p["income_kobo"], "cost_kobo": p["cost_kobo"], "profit_kobo": p["profit_kobo"], "entries": n})
    none = reports.pnl(db, start, end, 0)
    n0 = db.scalar(select(func.count(Txn.id)).where(Txn.voided_at.is_(None), Txn.branch_id.is_(None), Txn.date >= start, Txn.date <= end)) or 0
    if none["income_kobo"] or none["cost_kobo"] or n0:
        rows.append({"id": 0, "name": "No branch", "income_kobo": none["income_kobo"], "cost_kobo": none["cost_kobo"], "profit_kobo": none["profit_kobo"], "entries": n0})
    whole = reports.pnl(db, start, end)
    return {"start": start.isoformat(), "end": end.isoformat(), "branches": rows,
            "total": {"income_kobo": whole["income_kobo"], "cost_kobo": whole["cost_kobo"], "profit_kobo": whole["profit_kobo"]}}
