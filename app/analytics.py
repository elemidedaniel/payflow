"""Cash-flow history, ageing, activity and the health score. Pure calculation: no formatting, no invented numbers."""
from __future__ import annotations

import statistics
from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock, ledger, reports
from .models import Account, Category, Party, Txn

PERIODS = ("d", "w", "m", "y")


def _cash_txns(db: Session):
    """Daily totals per direction. Same figures as reading every entry, but a few hundred rows instead of tens of thousands."""
    return list(db.execute(select(Txn.date, Txn.kind, func.sum(Txn.amount_kobo).label("amount_kobo")).where(Txn.voided_at.is_(None), Txn.kind.in_(("in", "out"))).group_by(Txn.date, Txn.kind)))


def _first_date(db: Session) -> date | None:
    t = db.scalars(select(Txn.date).where(Txn.voided_at.is_(None)).order_by(Txn.date).limit(1)).first()
    return t


def _buckets(period: str, today: date, first: date | None) -> list[tuple[date, date, str]]:
    out: list[tuple[date, date, str]] = []
    if period == "d":
        for i in range(29, -1, -1):
            d = today - timedelta(days=i)
            out.append((d, d, d.strftime("%d %b")))
    elif period == "w":
        for i in range(11, -1, -1):
            e = today - timedelta(days=7 * i)
            out.append((e - timedelta(days=6), e, (e - timedelta(days=6)).strftime("%d %b")))
    elif period == "m":
        cur = today.replace(day=1)
        for i in range(11, -1, -1):
            s = reports.add_months(cur, -i)
            e = min(reports.add_months(s, 1) - timedelta(days=1), today)
            out.append((s, e, s.strftime("%b")))
    else:
        y0 = max(first.year if first else today.year, today.year - 4)
        for y in range(y0, today.year + 1):
            out.append((date(y, 1, 1), min(date(y, 12, 31), today), str(y)))
    return out


def cashflow(db: Session, period: str) -> dict:
    period = period if period in PERIODS else "w"
    today = clock.today()
    txns = _cash_txns(db)
    opening = sum(a.opening_kobo for a in db.scalars(select(Account)))
    first_d = _first_date(db)
    bks = _buckets(period, today, first_d)
    keep = {"d": 14, "w": 6, "m": 3, "y": 1}[period]
    while first_d and len(bks) > keep and bks[0][1] < first_d:
        bks.pop(0)
    first_start = bks[0][0]
    bal = opening + sum(t.amount_kobo if t.kind == "in" else -t.amount_kobo for t in txns if t.date < first_start)
    start_balance = bal
    rows = []
    for s, e, label in bks:
        i = sum(t.amount_kobo for t in txns if t.kind == "in" and s <= t.date <= e)
        o = sum(t.amount_kobo for t in txns if t.kind == "out" and s <= t.date <= e)
        bal += i - o
        rows.append({"start": s.isoformat(), "end": e.isoformat(), "label": label, "in_kobo": i, "out_kobo": o, "net_kobo": i - o, "balance_kobo": bal})
    span = (bks[-1][1] - bks[0][0]).days + 1
    ps = bks[0][0] - timedelta(days=span)
    pe = bks[0][0] - timedelta(days=1)
    prev_in = sum(t.amount_kobo for t in txns if t.kind == "in" and ps <= t.date <= pe)
    prev_out = sum(t.amount_kobo for t in txns if t.kind == "out" and ps <= t.date <= pe)
    has_prev = bool(_first_date(db)) and _first_date(db) <= pe
    tot_in, tot_out = sum(r["in_kobo"] for r in rows), sum(r["out_kobo"] for r in rows)
    hi = max(rows, key=lambda r: r["balance_kobo"])
    lo = min(rows, key=lambda r: r["balance_kobo"])
    avail = {"d": True, "w": True, "m": bool(first_d and (today - first_d).days >= 45), "y": bool(first_d and first_d.year < today.year)}
    return {"period": period, "available": avail, "start_balance_kobo": start_balance, "buckets": rows,
            "totals": {"in_kobo": tot_in, "out_kobo": tot_out, "net_kobo": tot_in - tot_out},
            "previous": {"in_kobo": prev_in, "out_kobo": prev_out, "net_kobo": prev_in - prev_out} if has_prev else None,
            "peak": {"label": hi["label"], "end": hi["end"], "balance_kobo": hi["balance_kobo"]},
            "low": {"label": lo["label"], "end": lo["end"], "balance_kobo": lo["balance_kobo"]}}


def _ageing(db: Session, kind: str) -> dict:
    views = ledger.open_invoices(db, kind)
    keys = ["not_due", "d1_30", "d31_60", "d61"]
    b = {k: {"kobo": 0, "count": 0} for k in keys}
    by_party: dict[str, int] = defaultdict(int)
    for v in views:
        d = v["days_overdue"]
        k = "not_due" if d <= 0 else "d1_30" if d <= 30 else "d31_60" if d <= 60 else "d61"
        b[k]["kobo"] += v["open_kobo"]
        b[k]["count"] += 1
        by_party[v["party"]] += v["open_kobo"]
    top = sorted(by_party.items(), key=lambda x: -x[1])[:4]
    return {"buckets": b, "total_kobo": sum(v["open_kobo"] for v in views), "top": [{"name": n, "kobo": k} for n, k in top]}


def _project(cf_w: dict, db: Session, cash: int) -> dict:
    first = _first_date(db)
    today = clock.today()
    if not first or (today - first).days < 56:
        return {"available": False, "reason": "Needs at least 8 weeks of records. Keep recording and this will appear."}
    nets = [r["net_kobo"] for r in cf_w["buckets"][-8:]]
    avg = round(statistics.mean(nets))
    sd = round(statistics.pstdev(nets))
    pts = [{"week": k, "base_kobo": cash + avg * k, "low_kobo": cash + (avg - sd) * k, "high_kobo": cash + (avg + sd) * k} for k in range(0, 9)]
    run_out = None
    if avg < 0 and cash > 0:
        run_out = (today + timedelta(days=round(cash / -avg * 7))).isoformat()
    return {"available": True, "avg_weekly_net_kobo": avg, "spread_kobo": sd, "points": pts, "cash_runs_out_on": run_out,
            "basis": "Average weekly net cash of your last 8 weeks, with one standard deviation either side. An estimate, not a promise."}


def health(db: Session, home: dict, pnl30: dict) -> dict:
    parts = []
    runway = home["runway_weeks"]
    if home["weekly_burn_kobo"] > 0:
        pts = round(min(runway or 0, 12) / 12 * 30, 1)
        parts.append({"key": "runway", "label": "Cash runway", "max": 30, "points": pts, "value": f"{runway or 0} weeks of spending", "rule": "Full marks at 12 weeks or more, in proportion below that."})
    ot, yo = home["owed_to_you"], home["you_owe"]
    if ot["total"] > 0:
        pts = round((1 - ot["overdue"] / ot["total"]) * 25, 1)
        parts.append({"key": "collect", "label": "Customers paying on time", "max": 25, "points": pts, "value": f"{round(100 - ot['overdue'] * 100 / ot['total'])}% of money owed to you is not late", "rule": "Share of customer balances that are not past due."})
    if yo["total"] > 0:
        pts = round((1 - yo["overdue"] / yo["total"]) * 25, 1)
        parts.append({"key": "pay", "label": "Suppliers paid on time", "max": 25, "points": pts, "value": f"{round(100 - yo['overdue'] * 100 / yo['total'])}% of what you owe is not overdue", "rule": "Share of supplier bills that are not past due."})
    if pnl30["income_kobo"] > 0:
        m = pnl30["margin_pct"] or 0
        pts = round(max(0, min(m, 15)) / 15 * 20, 1)
        parts.append({"key": "margin", "label": "Profit margin", "max": 20, "points": pts, "value": f"{m}% over the last 30 days", "rule": "Full marks at 15% or more; nothing for a loss."})
    mx = sum(p["max"] for p in parts)
    if mx < 40:
        return {"available": False, "parts": parts, "reason": "Not enough records yet to score fairly."}
    score = round(sum(p["points"] for p in parts) * 100 / mx)
    band = "Strong" if score >= 75 else "Watch" if score >= 50 else "Needs attention"
    return {"available": True, "score": score, "band": band, "parts": parts,
            "method": "Rules-based summary of your own records. Parts with no data are left out and the rest are rescaled to 100. It is not a credit rating."}


def analytics(db: Session) -> dict:
    today = clock.today()
    h = reports.home(db)
    cur = reports.pnl(db, today - timedelta(days=29), today)
    prv = reports.pnl(db, today - timedelta(days=59), today - timedelta(days=30))
    pmap = {r["name"]: r["kobo"] for r in prv["costs"]}
    imap = {r["name"]: r["kobo"] for r in prv["income"]}
    cats = [{"name": r["name"], "icon": r["icon"], "now_kobo": r["kobo"], "prev_kobo": pmap.get(r["name"], 0)} for r in cur["costs"][:8]]
    inc = [{"name": r["name"], "icon": r["icon"], "now_kobo": r["kobo"], "prev_kobo": imap.get(r["name"], 0)} for r in cur["income"][:5]]
    # money flow
    def top(rows, n):
        t = rows[:n]
        rest = sum(r["kobo"] for r in rows[n:])
        return [{"name": r["name"], "kobo": r["kobo"]} for r in t] + ([{"name": "Everything else", "kobo": rest}] if rest else [])
    flow = {"income": top(cur["income"], 3), "costs": top(cur["costs"], 4), "income_kobo": cur["income_kobo"], "cost_kobo": cur["cost_kobo"], "profit_kobo": cur["profit_kobo"]}
    # activity
    since = today - timedelta(days=181)
    cat = {c.id: c for c in db.scalars(select(Category))}
    parties = {p.id: p.name for p in db.scalars(select(Party))}
    day: dict[str, dict] = {}
    recent = []
    for t in db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.date >= since).order_by(Txn.date)):
        d = day.setdefault(t.date.isoformat(), {"count": 0, "in_kobo": 0, "out_kobo": 0})
        d["count"] += 1
        if t.kind == "in":
            d["in_kobo"] += t.amount_kobo
        elif t.kind == "out":
            d["out_kobo"] += t.amount_kobo
        if t.kind in ("in", "out") and t.date >= today - timedelta(days=29):
            recent.append(t)
    big = sorted(recent, key=lambda t: -t.amount_kobo)[:5]
    largest = [{"id": t.id, "date": t.date.isoformat(), "kind": t.kind, "amount_kobo": t.amount_kobo, "category": cat[t.category_id].name if t.category_id in cat else "Not sorted yet",
                "party": parties.get(t.party_id, "")} for t in big]
    ins_ = [t for t in recent if t.kind == "in"]
    outs = [t for t in recent if t.kind == "out"]
    stats = {"in_count": len(ins_), "out_count": len(outs), "avg_in_kobo": round(sum(t.amount_kobo for t in ins_) / len(ins_)) if ins_ else 0,
             "avg_out_kobo": round(sum(t.amount_kobo for t in outs) / len(outs)) if outs else 0}
    # accounts
    mv: dict[int, dict] = {a.id: {"in": 0, "out": 0} for a in db.scalars(select(Account))}
    for t in db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.date >= today - timedelta(days=29))):
        if t.kind == "in":
            mv[t.account_id]["in"] += t.amount_kobo
        elif t.kind == "out":
            mv[t.account_id]["out"] += t.amount_kobo
        elif t.kind == "transfer":
            mv[t.account_id]["out"] += t.amount_kobo
            if t.to_account_id in mv:
                mv[t.to_account_id]["in"] += t.amount_kobo
    accounts = [{**a, "in_kobo": mv.get(a["id"], {}).get("in", 0), "out_kobo": mv.get(a["id"], {}).get("out", 0)} for a in h["accounts"]]
    cf_w = cashflow(db, "w")
    return {"today": today.isoformat(), "income_by_category": inc, "cost_by_category": cats, "flow": flow,
            "receivables": _ageing(db, "receivable"), "payables": _ageing(db, "payable"),
            "activity": {"days": day, "since": since.isoformat(), "largest": largest, "stats": stats},
            "accounts": accounts, "projection": _project(cf_w, db, h["cash_kobo"]), "health": health(db, h, cur), "cash_kobo": h["cash_kobo"]}
