"""Checks that the books agree with themselves. A failure here means data was damaged, not that the owner did something wrong."""
from __future__ import annotations

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from . import ledger
from .models import Account, Category, Invoice, Txn


def check(db: Session) -> list[dict]:
    live = Txn.voided_at.is_(None)
    out: list[dict] = []
    # 1. balances recomputed with plain SQL must equal the app's own figure
    bal = ledger.account_balances(db)
    for a in db.scalars(select(Account)):
        ins = db.scalar(select(func.coalesce(func.sum(Txn.amount_kobo), 0)).where(live, Txn.account_id == a.id, Txn.kind == "in"))
        outs = db.scalar(select(func.coalesce(func.sum(Txn.amount_kobo), 0)).where(live, Txn.account_id == a.id, Txn.kind.in_(("out", "transfer"))))
        tin = db.scalar(select(func.coalesce(func.sum(Txn.amount_kobo), 0)).where(live, Txn.to_account_id == a.id, Txn.kind == "transfer"))
        if a.opening_kobo + ins - outs + tin != bal.get(a.id, 0):
            out.append({"code": "balance", "detail": f"Balance of {a.name} does not match its entries."})
    # 2. entries must make sense
    n = db.scalar(select(func.count(Txn.id)).where(live, Txn.amount_kobo <= 0))
    if n:
        out.append({"code": "amount", "detail": f"{n} entries have a zero or negative amount."})
    n = db.scalar(select(func.count(Txn.id)).where(live, Txn.kind == "transfer", (Txn.to_account_id.is_(None)) | (Txn.to_account_id == Txn.account_id)))
    if n:
        out.append({"code": "transfer", "detail": f"{n} transfers do not have two different accounts."})
    n = db.execute(text("select count(*) from txns t left join accounts a on a.id=t.account_id where a.id is null")).scalar()
    if n:
        out.append({"code": "orphan", "detail": f"{n} entries point to an account that does not exist."})
    # 3. nobody paid more than an invoice's total, and nothing was paid on a void invoice
    paid = ledger.paid_map(db)
    for i in db.scalars(select(Invoice)):
        p = paid.get(i.id, 0)
        if i.voided_at is None and p > i.total_kobo:
            out.append({"code": "overpaid", "detail": f"{i.number} has more paid than its total."})
        if i.voided_at is not None and p:
            out.append({"code": "void-paid", "detail": f"{i.number} is cancelled but still has payments."})
    return out
