"""The weekly report card: one page an owner can read in a minute, or send to a partner or accountant.

Every figure is computed from the recorded entries. Nothing is estimated and no AI writes the numbers.
"""
from __future__ import annotations

import html
from datetime import date, timedelta

from sqlalchemy.orm import Session

from . import clock, collections, ledger, reports, stock


def _n(k: int) -> str:
    return f"₦{k / 100:,.0f}" if k % 100 == 0 else f"₦{k / 100:,.2f}"


def _change(now: int, before: int) -> dict:
    d = now - before
    return {"kobo": d, "pct": round(d * 100 / abs(before)) if before else None, "dir": "up" if d > 0 else "down" if d < 0 else "same"}


def card(db: Session, end: date | None = None) -> dict:
    end = end or clock.today()
    start = end - timedelta(days=6)
    cur = reports.pnl(db, start, end)
    prev = reports.pnl(db, start - timedelta(days=7), start - timedelta(days=1))
    cash = sum(ledger.account_balances(db).values())
    recv, pay = ledger.owed_totals(db, "receivable"), ledger.owed_totals(db, "payable")
    late = [r for r in collections.queue(db)["items"] if r["overdue_kobo"] > 0][:5]
    bills = [b for b in ledger.open_invoices(db, "payable") if date.fromisoformat(b["due_date"]) <= end + timedelta(days=7)]
    st = stock.listing(db)["summary"]
    low = (st.get("low", 0) or 0) + (st.get("out", 0) or 0)
    top_costs, top_income = cur["costs"][:3], cur["income"][:3]
    ch = _change(cur["profit_kobo"], prev["profit_kobo"])
    if not (cur["income_kobo"] or cur["cost_kobo"]):
        headline = "Nothing was recorded this week."
    else:
        word = "profit" if cur["profit_kobo"] >= 0 else "loss"
        trend = {"up": f", up {_n(abs(ch['kobo']))} on last week", "down": f", down {_n(abs(ch['kobo']))} on last week", "same": ", the same as last week"}[ch["dir"]]
        headline = f"You made a {word} of {_n(abs(cur['profit_kobo']))} this week{trend}."
    todo = []
    if late:
        todo.append(f"Chase {len(late)} late customer{'s' if len(late) != 1 else ''} owing {_n(sum(r['overdue_kobo'] for r in late))}.")
    if bills:
        todo.append(f"{len(bills)} supplier bill{'s' if len(bills) != 1 else ''} due within a week: {_n(sum(b['open_kobo'] for b in bills))}.")
    if low:
        todo.append(f"{low} product{'s' if low != 1 else ''} running low or out of stock.")
    return {"start": start.isoformat(), "end": end.isoformat(), "headline": headline,
            "income_kobo": cur["income_kobo"], "cost_kobo": cur["cost_kobo"], "profit_kobo": cur["profit_kobo"],
            "prev_income_kobo": prev["income_kobo"], "prev_cost_kobo": prev["cost_kobo"], "prev_profit_kobo": prev["profit_kobo"],
            "income_change": _change(cur["income_kobo"], prev["income_kobo"]), "profit_change": ch,
            "cash_kobo": cash, "owed_to_you_kobo": recv["total"], "overdue_kobo": recv["overdue"], "you_owe_kobo": pay["total"],
            "top_income": [{"name": r["name"], "kobo": r["kobo"]} for r in top_income], "top_costs": [{"name": r["name"], "kobo": r["kobo"]} for r in top_costs],
            "late": [{"name": r["name"], "overdue_kobo": r["overdue_kobo"], "days_late": r["days_late"]} for r in late],
            "bills_due": [{"number": b["number"], "party": b.get("party", ""), "due_date": b["due_date"], "open_kobo": b["open_kobo"]} for b in bills[:5]],
            "low_stock": low, "todo": todo}


def _d(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d %b")


def as_text(c: dict, business: str) -> str:
    L = [f"{business}: weekly report card", f"{_d(c['start'])} to {_d(c['end'])}", "", c["headline"], "",
         f"Money in:    {_n(c['income_kobo'])}", f"Money out:   {_n(c['cost_kobo'])}", f"Profit:      {_n(c['profit_kobo'])}", "",
         f"Cash now:    {_n(c['cash_kobo'])}", f"Owed to you: {_n(c['owed_to_you_kobo'])} ({_n(c['overdue_kobo'])} late)", f"You owe:     {_n(c['you_owe_kobo'])}"]
    if c["todo"]:
        L += ["", "Needs you:"] + [f"- {t}" for t in c["todo"]]
    if c["late"]:
        L += ["", "Late customers:"] + [f"- {r['name']}: {_n(r['overdue_kobo'])}, {r['days_late']} days late" for r in c["late"]]
    L += ["", "Prepared by PayFlow from your recorded entries."]
    return "\n".join(L)


def as_html(c: dict, business: str) -> str:
    e = html.escape
    row = lambda a, b, bold=False: f"<tr><td style='padding:6px 0;color:#555'>{e(a)}</td><td style='padding:6px 0;text-align:right;{'font-weight:700;' if bold else ''}'>{e(b)}</td></tr>"
    todo = "".join(f"<li>{e(t)}</li>" for t in c["todo"])
    late = "".join(row(f"{r['name']} ({r['days_late']}d late)", _n(r["overdue_kobo"])) for r in c["late"])
    return (f"<div style='font-family:Arial,sans-serif;max-width:520px;margin:auto;color:#111'><h2 style='margin:0'>{e(business)}</h2>"
            f"<p style='color:#555;margin:4px 0 16px'>Weekly report card · {_d(c['start'])} to {_d(c['end'])}</p>"
            f"<p style='font-size:18px;line-height:1.4'><b>{e(c['headline'])}</b></p>"
            f"<table style='width:100%;border-collapse:collapse'>{row('Money in', _n(c['income_kobo']))}{row('Money out', _n(c['cost_kobo']))}{row('Profit', _n(c['profit_kobo']), True)}"
            f"{row('Cash now', _n(c['cash_kobo']))}{row('Owed to you', _n(c['owed_to_you_kobo']))}{row('You owe', _n(c['you_owe_kobo']))}</table>"
            f"{'<h3>Needs you</h3><ul>' + todo + '</ul>' if todo else ''}{'<h3>Late customers</h3><table style=\"width:100%\">' + late + '</table>' if late else ''}"
            f"<p style='color:#888;font-size:12px;margin-top:20px'>Prepared by PayFlow from your recorded entries.</p></div>")
