"""Forward-looking and watch-dog features, all computed from recorded entries.

scenario()  cash week by week from money already owed, bills and repeating costs, with the owner's what-ifs applied.
anomalies() entries worth a second look: probable duplicates, unusually large costs.
scores()    how reliably each customer or supplier settles.
"""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock, ledger, recurring
from .models import Category, Party, Txn

WEEKS = 12


def _week(d: date, start: date) -> int:
    return max(0, (d - start).days // 7)


def _flows(db: Session, p: dict) -> list[dict]:
    today = clock.today()
    wk = [{"start": (today + timedelta(days=7 * i)).isoformat(), "in": 0, "out": 0} for i in range(WEEKS)]
    delay_all = int(p.get("delay_days") or 0)
    pid, pdelay = p.get("party_id"), int(p.get("party_delay_days") or 0)
    for v in ledger.open_invoices(db, "receivable"):
        due = date.fromisoformat(v["due_date"]) + timedelta(days=delay_all + (pdelay if pid and v["party_id"] == pid else 0))
        due = max(due, today)
        i = _week(due, today)
        if i < WEEKS:
            wk[i]["in"] += v["open_kobo"]
    for v in ledger.open_invoices(db, "payable"):
        i = _week(max(date.fromisoformat(v["due_date"]), today), today)
        if i < WEEKS:
            wk[i]["out"] += v["open_kobo"]
    end = today + timedelta(days=7 * WEEKS)
    for r in recurring.active(db):
        d, guard = r.next_date, 0
        while d < end and guard < 60:
            i = _week(max(d, today), today)
            if i < WEEKS:
                wk[i]["out"] += r.amount_kobo
            d = recurring.advance(r, d)
            guard += 1
    extra = int(p.get("extra_monthly_kobo") or 0)
    if extra > 0:
        for i in range(0, WEEKS, 4):
            wk[i]["out"] += extra
    one, at = int(p.get("one_off_kobo") or 0), min(max(int(p.get("one_off_week") or 0), 0), WEEKS - 1)
    if one > 0:
        wk[at]["out"] += one
    sales = int(p.get("sales_per_week_kobo") or 0)
    if sales > 0:
        for w in wk:
            w["in"] += sales
    return wk


def _line(wk: list[dict], cash: int) -> list[dict]:
    bal, out = cash, []
    for w in wk:
        bal += w["in"] - w["out"]
        out.append({**w, "net": w["in"] - w["out"], "balance": bal})
    return out


def scenario(db: Session, p: dict) -> dict:
    cash = sum(ledger.account_balances(db).values())
    base = _line(_flows(db, {}), cash)
    what = _line(_flows(db, p), cash)
    low = min(what, key=lambda w: w["balance"])
    short = next((i for i, w in enumerate(what) if w["balance"] < 0), None)
    bshort = next((i for i, w in enumerate(base) if w["balance"] < 0), None)
    changed = any(p.get(k) for k in ("delay_days", "party_delay_days", "extra_monthly_kobo", "one_off_kobo", "sales_per_week_kobo"))
    if short is None:
        msg = "Cash stays above zero for the next 12 weeks."
    else:
        msg = f"Cash first goes below zero in week {short + 1} (starting {what[short]['start']})."
    return {"cash_kobo": cash, "baseline": base, "scenario": what, "changed": changed, "first_short_week": short, "baseline_short_week": bshort,
            "lowest": {"balance_kobo": low["balance"], "week": what.index(low)}, "message": msg,
            "note": "Uses only money already owed to you, supplier bills and repeating costs. New sales are not counted unless you add an estimate yourself, so this is the cautious view."}


def anomalies(db: Session) -> list[dict]:
    today = clock.today()
    out: list[dict] = []
    since = today - timedelta(days=14)
    rows = list(db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.date >= since, Txn.kind.in_(("in", "out")), Txn.invoice_id.is_(None))))
    groups: dict[tuple, list[Txn]] = defaultdict(list)
    for t in rows:
        groups[(t.account_id, t.date, t.kind, t.amount_kobo, t.party_id, (t.note or "").strip().lower())].append(t)
    for (_, d, kind, amt, *_), ts in groups.items():
        if len(ts) >= 2 and amt >= 100_000:
            out.append({"id": f"dup-{ts[0].id}", "type": "duplicate", "level": "warn", "txn_ids": [t.id for t in ts], "amount_kobo": amt, "date": d.isoformat(),
                        "title": f"{len(ts)} identical {'sales' if kind == 'in' else 'payments'} on {d.isoformat()}", "body": "Same amount, account, date and note. If one was typed twice, delete the extra."})
    cats = {c.id: c.name for c in db.scalars(select(Category))}
    hist: dict[int, list[int]] = defaultdict(list)
    for t in db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.kind == "out", Txn.date < since, Txn.category_id.is_not(None), Txn.invoice_id.is_(None))):
        hist[t.category_id].append(t.amount_kobo)
    for t in rows:
        h = hist.get(t.category_id or 0, [])
        if t.kind == "out" and len(h) >= 5 and t.amount_kobo >= 500_000:
            med = statistics.median(h)
            if med > 0 and t.amount_kobo >= 4 * med:
                out.append({"id": f"big-{t.id}", "type": "outlier", "level": "info", "txn_ids": [t.id], "amount_kobo": t.amount_kobo, "date": t.date.isoformat(),
                            "title": f"Unusually large {cats.get(t.category_id, 'cost')} entry", "body": f"This is about {round(t.amount_kobo / med)}× what you normally record for this category (typical {med // 100:,} naira). Check it is right."})
    return out


def scores(db: Session, kind: str) -> list[dict]:
    """Reliability from invoices that were fully paid: how many days after the due date money arrived."""
    invoice_kind = "receivable" if kind == "customer" else "payable"
    from .models import Invoice
    invs = list(db.scalars(select(Invoice).where(Invoice.kind == invoice_kind, Invoice.voided_at.is_(None))))
    paid = ledger.paid_map(db, [i.id for i in invs]) if invs else {}
    last = {r[0]: r[1] for r in db.execute(select(Txn.invoice_id, func.max(Txn.date)).where(Txn.voided_at.is_(None), Txn.invoice_id.is_not(None)).group_by(Txn.invoice_id))}
    by: dict[int, list[int]] = defaultdict(list)
    open_late: dict[int, int] = defaultdict(int)
    for i in invs:
        v = ledger.invoice_view(i, paid.get(i.id, 0))
        if v["open_kobo"] == 0 and i.id in last:
            by[i.party_id].append((last[i.id] - i.due_date).days)
        elif v["status"] == "overdue":
            open_late[i.party_id] += 1
    names = {p.id: p.name for p in db.scalars(select(Party))}
    res = []
    for pid in set(by) | set(open_late):
        d = by.get(pid, [])
        if len(d) + open_late.get(pid, 0) < 2:
            continue
        on_time = sum(1 for x in d if x <= 0)
        pct = round(on_time * 100 / max(1, len(d) + open_late.get(pid, 0)))
        avg_late = round(statistics.mean([max(x, 0) for x in d])) if d else 0
        grade = "A" if pct >= 85 and avg_late <= 2 else "B" if pct >= 60 else "C" if pct >= 35 else "D"
        res.append({"party_id": pid, "name": names.get(pid, "?"), "grade": grade, "on_time_pct": pct, "avg_days_late": avg_late, "paid_count": len(d), "late_now": open_late.get(pid, 0)})
    return sorted(res, key=lambda r: ("ABCD".index(r["grade"]), -r["avg_days_late"]), reverse=True)
