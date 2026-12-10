"""Day-to-day summaries: the morning brief, per-person takings, and the first-run checklist. All read from recorded entries."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock, ledger, recurring
from .models import Audit, DayClose, Party, Totp, Txn, User


def _sum(db: Session, d0: date, d1: date, kind: str) -> int:
    return db.scalar(select(func.coalesce(func.sum(Txn.amount_kobo), 0)).where(Txn.voided_at.is_(None), Txn.kind == kind, Txn.date >= d0, Txn.date <= d1, Txn.invoice_id.is_(None))) or 0


def digest(db: Session) -> dict:
    t = clock.today()
    y = t - timedelta(days=1)
    recv = ledger.owed_totals(db, "receivable")
    pay = ledger.owed_totals(db, "payable")
    soon = [r for r in recurring.due_within(db, 3)]
    due_bills = sum(v["open_kobo"] for v in ledger.open_invoices(db, "payable") if date.fromisoformat(v["due_date"]) <= t + timedelta(days=3))
    cash = sum(ledger.account_balances(db).values())
    items = []
    if recv["overdue"]:
        items.append({"icon": "⏰", "text": f"{recv['overdue_parties']} customer(s) are late", "kobo": recv["overdue"], "route": "#/people?tab=customers&owing=1"})
    if due_bills:
        items.append({"icon": "📬", "text": "Supplier bills due in 3 days or already late", "kobo": due_bills, "route": "#/money?tab=owe"})
    if soon:
        items.append({"icon": "🔁", "text": ", ".join(r["name"] for r in soon[:3]) + " due soon", "kobo": sum(r["amount_kobo"] for r in soon), "route": "#/home"})
    return {"date": t.isoformat(), "cash_kobo": cash, "today": {"in_kobo": _sum(db, t, t, "in"), "out_kobo": _sum(db, t, t, "out")},
            "yesterday": {"in_kobo": _sum(db, y, y, "in"), "out_kobo": _sum(db, y, y, "out")}, "owed_to_you_kobo": recv["total"], "you_owe_kobo": pay["total"], "attention": items}


def staff_day(db: Session, d: date) -> dict:
    users = {u.id: u for u in db.scalars(select(User))}
    rows: dict[int | None, dict] = {}
    for uid, kind, n, s in db.execute(select(Txn.created_by, Txn.kind, func.count(Txn.id), func.sum(Txn.amount_kobo)).where(Txn.voided_at.is_(None), Txn.date == d, Txn.kind.in_(("in", "out"))).group_by(Txn.created_by, Txn.kind)):
        r = rows.setdefault(uid, {"user_id": uid, "name": users[uid].name if uid in users else "Unknown", "role": users[uid].role if uid in users else "", "sales_kobo": 0, "sales_count": 0, "costs_kobo": 0, "costs_count": 0})
        if kind == "in":
            r["sales_kobo"], r["sales_count"] = s, n
        else:
            r["costs_kobo"], r["costs_count"] = s, n
    closes = [{"account_id": c.account_id, "expected_kobo": c.expected_kobo, "counted_kobo": c.counted_kobo, "difference_kobo": c.counted_kobo - c.expected_kobo, "by": users[c.by_user].name if c.by_user in users else ""}
              for c in db.scalars(select(DayClose).where(DayClose.date == d))]
    return {"date": d.isoformat(), "people": sorted(rows.values(), key=lambda r: -r["sales_kobo"]), "closes": closes}


def onboarding(db: Session) -> dict:
    def has(q):
        return bool(db.scalar(q))
    steps = [
        ("sale", "Record your first sale", "Tap + and choose Sold something.", has(select(func.count(Txn.id)).where(Txn.kind == "in", Txn.voided_at.is_(None))), "#/home"),
        ("cost", "Record a cost", "Rent, stock, transport: anything you paid for.", has(select(func.count(Txn.id)).where(Txn.kind == "out", Txn.voided_at.is_(None))), "#/home"),
        ("person", "Add a customer or supplier", "So you can track who owes you and who you owe.", has(select(func.count(Party.id))), "#/people"),
        ("repeat", "Set up a repeating cost", "Rent or salaries, so PayFlow warns you before they are due.", has(select(func.count()).select_from(recurring.Recurring)), "#/home"),
        ("team", "Add a team member", "Give staff their own sign-in with limited access.", (db.scalar(select(func.count(User.id))) or 0) > 1, "#/home"),
        ("backup", "Download a backup", "Settings > Back up my data. Keep a copy somewhere safe.", has(select(func.count(Audit.id)).where(Audit.action == "backup.download")), "#/home"),
        ("2fa", "Turn on two-step sign-in", "Protects the owner account even if the password leaks.", has(select(func.count(Totp.user_id)).where(Totp.enabled.is_(True))), "#/home"),
    ]
    items = [{"key": k, "title": t, "hint": h, "done": d, "route": r} for k, t, h, d, r in steps]
    return {"items": items, "done": sum(1 for i in items if i["done"]), "total": len(items)}
