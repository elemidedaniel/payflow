"""Rule-based findings. Each one is computed from the books and says exactly why it fired."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock, ledger, recurring, reports
from .models import DayClose, Invoice, Party, Txn


def n(k: int) -> str:
    return f"₦{k / 100:,.0f}" if k % 100 == 0 else f"₦{k / 100:,.2f}"


def findings(db: Session) -> list[dict]:
    out: list[dict] = []
    today = clock.today()
    parties = {p.id: p.name for p in db.scalars(select(Party))}
    recv, pay = ledger.owed_totals(db, "receivable"), ledger.owed_totals(db, "payable")
    bal = sum(ledger.account_balances(db).values())

    # 1. late customers
    if recv["overdue"] > 0:
        late = defaultdict(int)
        for v in ledger.open_invoices(db, "receivable"):
            if v["status"] == "overdue":
                late[v["party_id"]] += v["open_kobo"]
        top = max(late, key=late.get)
        out.append({"id": "late-customers", "level": "warn", "icon": "⏰", "title": f"{recv['overdue_parties']} customer{'s' if recv['overdue_parties'] != 1 else ''} paid late: {n(recv['overdue'])}",
                    "body": f"{parties[top]} owes the most ({n(late[top])}). A friendly reminder now works better than one next month.", "action": {"label": "See who owes you", "route": "#/people?tab=customers&owing=1"}})
    from . import intelligence, integrity
    bad = integrity.check(db)
    if bad:
        out.append({"id": "integrity", "level": "critical", "icon": "🛟", "title": "Your books failed a safety check", "body": bad[0]["detail"] + " Take a backup now (Settings) and contact support before entering more.", "action": {"label": "Open settings", "route": "#/home"}})
    for a in [x for x in intelligence.anomalies(db) if x["type"] != "duplicate"][:3]:
        out.append({"id": a["id"], "level": a["level"], "icon": "🔎", "title": a["title"], "body": a["body"], "action": {"label": "Check entries", "route": "#/money"}})
    try:
        from . import stock
        sl = stock.listing(db)["items"]
        low = [i for i in sl if i["status"] == "low" or (i["status"] == "out" and (i["reorder_level"] or i["sold_30d"]))]
        if low:
            names = ", ".join(i["name"] for i in low[:3]) + (f" and {len(low) - 3} more" if len(low) > 3 else "")
            out.append({"id": "low-stock", "level": "warn", "icon": "📦", "title": f"{len(low)} product{'s' if len(low) != 1 else ''} running low or out", "body": f"{names}. Restock before you lose sales.", "action": {"label": "See stock", "route": "#/products"}})
    except Exception:
        pass
    # 2. concentration
    if recv["total"] > 0:
        big = max(recv["by_party"], key=recv["by_party"].get)
        share = recv["by_party"][big] * 100 / recv["total"]
        if share >= 40 and recv["parties"] >= 2 and recv["total"] >= 5_000_000:
            out.append({"id": "debt-concentration", "level": "info", "icon": "🎯", "title": f"{round(share)}% of what you are owed sits with one customer",
                        "body": f"{parties[big]} owes {n(recv['by_party'][big])} of {n(recv['total'])}. If they pay late, your cash feels it.", "action": {"label": "Open customer", "route": f"#/party/{big}"}})
    # 3. supplier bills
    if pay["overdue"] > 0:
        out.append({"id": "overdue-bills", "level": "critical", "icon": "📬", "title": f"You owe suppliers {n(pay['overdue'])} past the due date",
                    "body": "Late payment can cost you supplier trust and credit. Pay the oldest bill first.", "action": {"label": "See bills", "route": "#/money?tab=owe"}})
    elif pay["due_week"] > 0:
        out.append({"id": "bills-due", "level": "info", "icon": "📅", "title": f"{n(pay['due_week'])} in supplier bills fall due this week",
                    "body": "Plan the cash so nothing goes late.", "action": {"label": "See bills", "route": "#/money?tab=owe"}})
    # 4. runway
    burn = reports.weekly_burn(db)
    if burn > 0:
        weeks = max(bal, 0) / burn
        if weeks < 2:
            out.append({"id": "runway", "level": "critical", "icon": "🚨", "title": f"Cash covers about {weeks:.1f} weeks of spending",
                        "body": f"You spend about {n(burn)} a week. Collect what you are owed ({n(recv['total'])}) and delay what you can.", "action": {"label": "See who owes you", "route": "#/people?tab=customers&owing=1"}})
        elif weeks < 4:
            out.append({"id": "runway", "level": "warn", "icon": "⚠️", "title": f"Cash covers about {weeks:.1f} weeks of spending",
                        "body": f"You spend about {n(burn)} a week. A few weeks is thin if a customer pays late.", "action": {"label": "See who owes you", "route": "#/people?tab=customers&owing=1"}})
    # 5. cost jumps (this month so far vs the same days last month)
    s, _ = reports.month_range(None)
    ps = reports.add_months(s, -1)
    day = min(today.day, 28)
    cur = reports.pnl(db, s, today)
    prev = reports.pnl(db, ps, ps.replace(day=day))
    pm = {r["name"]: r["kobo"] for r in prev["costs"]}
    for r in cur["costs"][:6]:
        was = pm.get(r["name"], 0)
        if r["name"] != "Not sorted yet" and was > 0 and r["kobo"] >= 2_000_000 and r["kobo"] > was * 1.4:
            out.append({"id": f"cost-{r['name']}", "level": "info", "icon": "📈", "title": f"{r['name']} is up {round((r['kobo'] / was - 1) * 100)}% on last month",
                        "body": f"{n(r['kobo'])} so far this month, against {n(was)} by the same day last month.", "action": {"label": "See the entries", "route": "#/money?tab=out"}})
            break
    # 6. owner took more than profit
    if cur["owner_took_kobo"] > 0 and cur["owner_took_kobo"] > max(cur["profit_kobo"], 0):
        out.append({"id": "owner-drawings", "level": "warn", "icon": "🙋", "title": "You took out more than the business earned this month",
                    "body": f"Profit so far {n(cur['profit_kobo'])}; you took {n(cur['owner_took_kobo'])}. Taking more than profit slowly drains the business.", "action": None})
    # 7. uncategorised
    unsorted = db.scalar(select(func.count(Txn.id)).where(Txn.voided_at.is_(None), Txn.category_id.is_(None), Txn.kind.in_(("in", "out")), Txn.invoice_id.is_(None))) or 0
    if unsorted:
        out.append({"id": "unsorted", "level": "info", "icon": "🏷️", "title": f"{unsorted} entr{'ies are' if unsorted != 1 else 'y is'} not sorted into a category",
                    "body": "Sorted entries make your profit report accurate.", "action": {"label": "Sort them", "route": "#/money?tab=unsorted"}})
    # 8. possible duplicates
    seen = defaultdict(list)
    for t in db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.kind.in_(("in", "out")), Txn.date >= today - timedelta(days=14))):
        seen[(t.date, t.kind, t.amount_kobo, t.party_id, t.category_id)].append(t)
    for key, rows in seen.items():
        if len(rows) >= 2 and key[2] >= 1_000_000:
            out.append({"id": f"dup-{rows[0].id}", "level": "info", "icon": "👯", "title": f"Two entries look identical: {n(key[2])} on {key[0].strftime('%d %b')}",
                        "body": "Same amount, same day, same person. If one is a mistake, undo it.", "action": {"label": "Check", "route": "#/money"}})
            break
    # 9. quiet books
    last = db.scalar(select(func.max(Txn.date)).where(Txn.voided_at.is_(None)))
    if last and (today - last).days >= 3:
        out.append({"id": "quiet", "level": "info", "icon": "📝", "title": f"Nothing recorded for {(today - last).days} days",
                    "body": "Record yesterday's sales and costs while you remember them.", "action": {"label": "Add now", "route": "add"}})
    # 10. till difference
    dc = db.scalar(select(DayClose).order_by(DayClose.id.desc()).limit(1))
    if dc and dc.counted_kobo != dc.expected_kobo and (today - dc.date).days <= 7:
        diff = dc.counted_kobo - dc.expected_kobo
        out.append({"id": "till-diff", "level": "warn", "icon": "💵", "title": f"The till was {n(abs(diff))} {'over' if diff > 0 else 'short'} on {dc.date.strftime('%d %b')}",
                    "body": "Check the day's entries for a missing sale or an unrecorded cost.", "action": None})
    # repeating costs
    due = recurring.due_within(db, 14)
    late = [d for d in due if d["status"] == "overdue"]
    if late:
        names = ", ".join(d["name"] for d in late[:3])
        out.append({"id": "recurring-overdue", "level": "warn", "icon": "🔁", "title": f"{len(late)} repeating cost{'s' if len(late) != 1 else ''} past the usual date: {n(sum(d['amount_kobo'] for d in late))}",
                    "body": f"{names} {'was' if len(late) == 1 else 'were'} expected by now. Mark {'it' if len(late) == 1 else 'them'} paid when the money goes, or skip this round.", "action": {"label": "See repeating costs", "route": "#/home"}})
    tot14 = sum(d["amount_kobo"] for d in due)
    if due and tot14 > bal > 0:
        out.append({"id": "obligations-vs-cash", "level": "critical", "icon": "🧭", "title": f"Repeating costs due in 14 days ({n(tot14)}) are more than your cash ({n(bal)})",
                    "body": "Without new sales or payments coming in, you would not cover them. Chase what customers owe you first.", "action": {"label": "See who owes you", "route": "#/people?tab=customers&owing=1"}})
    order = {"critical": 0, "warn": 1, "info": 2}
    out.sort(key=lambda f: order[f["level"]])
    return out
