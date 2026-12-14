"""A statement of account for one customer or supplier: what was billed, what was paid, and what is still owed.

Every figure comes from the recorded invoices and payments (voided ones are left out). It is built the way an accountant would:
balance brought forward + invoices - payments = balance now, with the unpaid invoices grouped by how late they are.
"""
from __future__ import annotations

import html
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock
from .errors import BusinessError
from .models import Invoice, Party, Setting, Txn

BUCKETS = [("Not yet due", None, 0), ("1–30 days late", 1, 30), ("31–60 days late", 31, 60), ("61–90 days late", 61, 90), ("Over 90 days late", 91, 10 ** 6)]


def _n(k: int) -> str:
    return "₦" + f"{k / 100:,.2f}".replace(".00", "")


def build(db: Session, party_id: int, start: date | None = None, end: date | None = None) -> dict:
    p = db.get(Party, party_id)
    if not p:
        raise BusinessError("That customer or supplier was not found.", status=404)
    end = end or clock.today()
    start = start or (end - timedelta(days=89))
    if start > end:
        raise BusinessError("The start date is after the end date.")
    if (end - start).days > 366 * 3:
        raise BusinessError("Choose a period of three years or less.")
    invs = list(db.scalars(select(Invoice).where(Invoice.party_id == party_id, Invoice.voided_at.is_(None)).order_by(Invoice.issue_date, Invoice.id)))
    pays = list(db.scalars(select(Txn).where(Txn.party_id == party_id, Txn.invoice_id.is_not(None), Txn.voided_at.is_(None), Txn.kind.in_(("in", "out"))).order_by(Txn.date, Txn.id)))
    num = {i.id: i.number for i in invs}
    brought = sum(i.total_kobo for i in invs if i.issue_date < start) - sum(t.amount_kobo for t in pays if t.date < start)
    events = [(i.issue_date, 0, i.id, "invoice", i) for i in invs if start <= i.issue_date <= end] + [(t.date, 1, t.id, "payment", t) for t in pays if start <= t.date <= end]
    lines, bal, billed, paid = [], brought, 0, 0
    for d, _o, _id, kind, obj in sorted(events, key=lambda e: e[:3]):
        if kind == "invoice":
            bal += obj.total_kobo
            billed += obj.total_kobo
            lines.append({"date": d.isoformat(), "type": "Opening balance" if obj.opening else "Invoice", "ref": obj.number, "note": "" if obj.opening else obj.note,
                          "debit_kobo": obj.total_kobo, "credit_kobo": 0, "balance_kobo": bal})
        else:
            bal -= obj.amount_kobo
            paid += obj.amount_kobo
            lines.append({"date": d.isoformat(), "type": "Payment", "ref": num.get(obj.invoice_id, ""), "note": "", "debit_kobo": 0, "credit_kobo": obj.amount_kobo, "balance_kobo": bal})
    # what is still unpaid at the end date, by how late it is
    ageing = {b[0]: 0 for b in BUCKETS}
    open_list = []
    for i in invs:
        if i.issue_date > end:
            continue
        left = i.total_kobo - sum(t.amount_kobo for t in pays if t.invoice_id == i.id and t.date <= end)
        if left <= 0:
            continue
        late = (end - i.due_date).days
        for name, lo, hi in BUCKETS:
            if (lo is None and late < 1) or (lo is not None and lo <= late <= hi):
                ageing[name] += left
                break
        open_list.append({"number": i.number, "issue_date": i.issue_date.isoformat(), "due_date": i.due_date.isoformat(), "open_kobo": left, "days_late": max(late, 0)})
    biz = db.get(Setting, "business")
    return {"party": {"id": p.id, "name": p.name, "kind": p.kind, "phone": p.phone}, "business": biz.value if biz else "", "start": start.isoformat(), "end": end.isoformat(),
            "brought_forward_kobo": brought, "billed_kobo": billed, "paid_kobo": paid, "balance_kobo": bal, "lines": lines, "open_invoices": open_list,
            "ageing": [{"label": k, "kobo": v} for k, v in ageing.items()], "customer": p.kind == "customer", "generated": clock.today().isoformat()}


def _d(iso: str) -> str:
    return date.fromisoformat(iso).strftime("%d %b %Y").lstrip("0")


def as_text(s: dict) -> str:
    """A short message for WhatsApp or SMS."""
    first = (s["party"]["name"].split() or ["there"])[0]
    biz = s["business"] or "us"
    if s["customer"]:
        head = f"Hello {first}, this is your statement from {biz} for {_d(s['start'])} to {_d(s['end'])}."
        owe = s["balance_kobo"]
        tail = f"You owe {_n(owe)}." if owe > 0 else ("Your account is clear. Thank you!" if owe == 0 else f"We owe you {_n(-owe)}.")
    else:
        head = f"Hello {first}, here is our record of your account with {biz} for {_d(s['start'])} to {_d(s['end'])}."
        owe = s["balance_kobo"]
        tail = f"We owe you {_n(owe)}." if owe > 0 else ("Nothing is owed on either side." if owe == 0 else f"You owe us {_n(-owe)}.")
    out = [head, "", f"Brought forward: {_n(s['brought_forward_kobo'])}", f"{'Billed' if s['customer'] else 'Bills'}: {_n(s['billed_kobo'])}", f"Payments: {_n(s['paid_kobo'])}", tail]
    if s["open_invoices"] and s["balance_kobo"] > 0:
        out += ["", "Unpaid:"] + [f"• {o['number']}: {_n(o['open_kobo'])}, due {_d(o['due_date'])}" + (f" ({o['days_late']} days late)" if o["days_late"] else "") for o in s["open_invoices"][:8]]
        if len(s["open_invoices"]) > 8:
            out.append(f"…and {len(s['open_invoices']) - 8} more")
    out += ["", f"Thank you, {biz}"] if s["business"] else ["", "Thank you"]
    return "\n".join(out)


def as_html(s: dict) -> str:
    e = html.escape
    rows = "".join(f"<tr><td>{e(_d(l['date']))}</td><td>{e(l['type'])}</td><td>{e(l['ref'])}</td><td style='text-align:right'>{_n(l['debit_kobo']) if l['debit_kobo'] else ''}</td>"
                   f"<td style='text-align:right'>{_n(l['credit_kobo']) if l['credit_kobo'] else ''}</td><td style='text-align:right'>{_n(l['balance_kobo'])}</td></tr>" for l in s["lines"])
    return (f"<div style='font-family:Arial,sans-serif;max-width:640px'><h2 style='margin:0'>{e(s['business'] or 'Statement')}</h2><p style='margin:4px 0 14px;color:#555'>Statement for {e(s['party']['name'])}, {e(_d(s['start']))} to {e(_d(s['end']))}</p>"
            f"<p>Brought forward <b>{_n(s['brought_forward_kobo'])}</b> · {'Billed' if s['customer'] else 'Bills'} <b>{_n(s['billed_kobo'])}</b> · Payments <b>{_n(s['paid_kobo'])}</b> · "
            f"<b>{'Balance' if s['balance_kobo'] >= 0 else 'Credit'}: {_n(abs(s['balance_kobo']))}</b></p>"
            f"<table style='border-collapse:collapse;width:100%;font-size:14px' cellpadding='6'><tr style='background:#eee'><th align='left'>Date</th><th align='left'>What</th><th align='left'>Ref</th><th align='right'>Billed</th><th align='right'>Paid</th><th align='right'>Balance</th></tr>{rows}</table></div>")
