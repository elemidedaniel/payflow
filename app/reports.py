"""Numbers the owner looks at. Everything here is computed by code, never by a model."""
from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock, ledger
from .models import Account, Category, DayClose, Invoice, Party, Txn

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def month_range(month: str | None) -> tuple[date, date]:
    if month:
        y, m = int(month[:4]), int(month[5:7])
    else:
        t = clock.today()
        y, m = t.year, t.month
    return date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])


def add_months(d: date, n: int) -> date:
    i = d.year * 12 + d.month - 1 + n
    return date(i // 12, i % 12 + 1, 1)


def pnl(db: Session, start: date, end: date, branch: int | None = None) -> dict:
    """Profit and loss. branch: None = whole business, 0 = entries with no branch, otherwise that branch only."""
    tb = (Txn.branch_id.is_(None) if branch == 0 else Txn.branch_id == branch) if branch is not None else None
    ib = (Invoice.branch_id.is_(None) if branch == 0 else Invoice.branch_id == branch) if branch is not None else None
    cats = {c.id: c for c in db.scalars(select(Category))}
    income: dict[str, dict] = defaultdict(lambda: {"kobo": 0, "icon": "❔"})
    cost: dict[str, dict] = defaultdict(lambda: {"kobo": 0, "icon": "❔"})
    owner_in = owner_out = 0

    def put(bucket, cid, amt, fallback):
        c = cats.get(cid)
        name = c.name if c else fallback
        bucket[name]["kobo"] += amt
        bucket[name]["icon"] = c.icon if c else "❔"
        bucket[name]["category_id"] = cid

    for t in db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.invoice_id.is_(None), Txn.kind.in_(("in", "out")), Txn.date >= start, Txn.date <= end, *([tb] if tb is not None else []))):
        c = cats.get(t.category_id)
        if c and c.kind == "owner":
            if t.kind == "in":
                owner_in += t.amount_kobo
            else:
                owner_out += t.amount_kobo
        elif t.kind == "in":
            put(income, t.category_id, t.amount_kobo, "Not sorted yet")
        else:
            put(cost, t.category_id, t.amount_kobo, "Not sorted yet")
    for i in db.scalars(select(Invoice).where(Invoice.voided_at.is_(None), Invoice.opening.is_(False), Invoice.issue_date >= start, Invoice.issue_date <= end, *([ib] if ib is not None else []))):
        if i.kind == "receivable":
            put(income, i.category_id, i.total_kobo, "Not sorted yet")
        else:
            put(cost, i.category_id, i.total_kobo, "Not sorted yet")
    inc_total = sum(v["kobo"] for v in income.values())
    cost_total = sum(v["kobo"] for v in cost.values())
    profit = inc_total - cost_total
    rows = lambda d: sorted(({"name": k, **v} for k, v in d.items()), key=lambda r: -r["kobo"])
    return {"start": start.isoformat(), "end": end.isoformat(), "income_kobo": inc_total, "cost_kobo": cost_total, "profit_kobo": profit,
            "margin_pct": round(profit * 100 / inc_total, 1) if inc_total else None, "income": rows(income), "costs": rows(cost),
            "owner_took_kobo": owner_out, "owner_added_kobo": owner_in}


def trend(db: Session, months: int = 6) -> list[dict]:
    first = add_months(clock.today().replace(day=1), -(months - 1))
    out = []
    for i in range(months):
        s = add_months(first, i)
        _, e = month_range(f"{s.year}-{s.month:02d}")
        p = pnl(db, s, e)
        out.append({"month": f"{s.year}-{s.month:02d}", "label": MONTHS[s.month - 1][:3], "income_kobo": p["income_kobo"], "cost_kobo": p["cost_kobo"], "profit_kobo": p["profit_kobo"]})
    return out


def cash_series(db: Session, weeks: int = 12) -> list[dict]:
    """Total money across accounts at the end of each of the last weeks, for the sparkline."""
    today = clock.today()
    total_open = sum(a.opening_kobo for a in db.scalars(select(Account)))
    txns = list(db.execute(select(Txn.date, Txn.kind, func.sum(Txn.amount_kobo).label("amount_kobo")).where(Txn.voided_at.is_(None), Txn.kind.in_(("in", "out"))).group_by(Txn.date, Txn.kind)))
    pts = []
    for w in range(weeks - 1, -1, -1):
        end = today - timedelta(days=7 * w)
        bal = total_open + sum(t.amount_kobo if t.kind == "in" else -t.amount_kobo for t in txns if t.date <= end)
        pts.append({"date": end.isoformat(), "kobo": bal})
    return pts


def weekly_burn(db: Session, weeks: int = 8) -> int:
    """Average money paid out per week over recent weeks (costs only: not transfers, not owner's money)."""
    today = clock.today()
    start = today - timedelta(days=7 * weeks)
    cats = {c.id: c for c in db.scalars(select(Category))}
    total = 0
    for t in db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.kind == "out", Txn.date > start)):
        c = cats.get(t.category_id)
        if c and c.kind == "owner":
            continue
        total += t.amount_kobo
    first = db.scalar(select(func.min(Txn.date)).where(Txn.voided_at.is_(None)))
    span_weeks = weeks if not first else max(1.0, min(weeks, (today - first).days / 7))
    return int(total / span_weeks)


def home(db: Session) -> dict:
    today = clock.today()
    bal = ledger.account_balances(db)
    accts = [{"id": a.id, "name": a.name, "kind": a.kind, "balance_kobo": bal.get(a.id, 0)} for a in db.scalars(select(Account).where(Account.active.is_(True)).order_by(Account.id))]
    cash = sum(a["balance_kobo"] for a in accts)
    burn = weekly_burn(db)
    recv, pay = ledger.owed_totals(db, "receivable"), ledger.owed_totals(db, "payable")
    cur = pnl(db, today - timedelta(days=29), today)
    prev = pnl(db, today - timedelta(days=59), today - timedelta(days=30))
    cats, parties, an = ledger.lookups(db)
    recent = [ledger.txn_view(t, cats, parties, an) for t in db.scalars(select(Txn).where(Txn.voided_at.is_(None)).order_by(Txn.date.desc(), Txn.id.desc()).limit(6))]
    closed_today = db.scalar(select(func.count(DayClose.id)).where(DayClose.date == today)) or 0
    todays = db.scalar(select(func.count(Txn.id)).where(Txn.voided_at.is_(None), Txn.date == today)) or 0
    return {"today": today.isoformat(), "cash_kobo": cash, "accounts": accts, "weekly_burn_kobo": burn,
            "runway_weeks": round(cash / burn, 1) if burn > 0 and cash > 0 else None,
            "owed_to_you": {k: v for k, v in recv.items() if k != "by_party"}, "you_owe": {k: v for k, v in pay.items() if k != "by_party"},
            "month": {"label": "Last 30 days", "income_kobo": cur["income_kobo"], "cost_kobo": cur["cost_kobo"], "profit_kobo": cur["profit_kobo"],
                      "prev_profit_kobo": prev["profit_kobo"], "prev_income_kobo": prev["income_kobo"]},
            "cash_series": cash_series(db), "recent": recent, "needs_close": bool(todays and not closed_today),
            "has_data": bool(db.scalar(select(func.count(Txn.id))) or db.scalar(select(func.count(Invoice.id))))}


def share_card(db: Session, month: str | None, business: str) -> dict:
    s, e = month_range(month)
    p = pnl(db, s, e)
    days: dict[int, int] = defaultdict(int)
    for t in db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.kind == "in", Txn.invoice_id.is_(None), Txn.date >= s, Txn.date <= e)):
        days[t.date.weekday()] += t.amount_kobo
    best = max(days, key=days.get) if days else None
    return {"business": business, "month": f"{MONTHS[s.month - 1]} {s.year}", "income_kobo": p["income_kobo"], "cost_kobo": p["cost_kobo"],
            "profit_kobo": p["profit_kobo"], "margin_pct": p["margin_pct"], "top_costs": p["costs"][:3], "top_income": p["income"][:1],
            "best_day": calendar.day_name[best] if best is not None else None}
