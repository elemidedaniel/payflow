"""Ask PayFlow. Plain-language questions answered by rules from the owner's own books.
Every number comes from code that reads recorded entries; no model writes figures. Each answer lists the facts it used."""
from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from . import clock, ledger, recurring, reports
from .models import Party

MON = {m.lower(): i + 1 for i, m in enumerate(reports.MONTHS)}
MON.update({m[:3].lower(): i + 1 for i, m in enumerate(reports.MONTHS)})
MON["sept"] = 9


def _amount(q: str) -> int | None:
    m = re.search(r"(?:₦|ngn|n)?\s*(\d[\d,]*(?:\.\d+)?)\s*(k|m|million|thousand)?\b", q.lower())
    if not m:
        return None
    v = float(m.group(1).replace(",", ""))
    v *= {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6}.get(m.group(2) or "", 1)
    return round(v * 100) if 0 < v < 1e12 else None


def _months(q: str) -> list[date]:
    """Month starts mentioned in the question, most recent past occurrence of each name."""
    t = clock.today()
    out: list[date] = []
    low = q.lower()
    if "last month" in low:
        out.append(reports.add_months(t.replace(day=1), -1))
    if "this month" in low:
        out.append(t.replace(day=1))
    for w in re.findall(r"[a-z]+", low):
        if w in MON:
            y = t.year if MON[w] <= t.month else t.year - 1
            d = date(y, MON[w], 1)
            if d not in out:
                out.append(d)
    return out


def _pnl(db: Session, start: date) -> dict:
    return reports.pnl(db, *reports.month_range(f"{start.year}-{start.month:02d}"))


def _label(d: date) -> str:
    return f"{reports.MONTHS[d.month - 1]} {d.year}"


def _cash(db: Session) -> int:
    return sum(ledger.account_balances(db).values())


def _swings(a: dict, b: dict, key: str, n: int = 3) -> list[tuple[str, int]]:
    ma, mb = {r["name"]: r["kobo"] for r in a[key]}, {r["name"]: r["kobo"] for r in b[key]}
    d = [(k, mb.get(k, 0) - ma.get(k, 0)) for k in set(ma) | set(mb)]
    return sorted([x for x in d if x[1]], key=lambda x: -abs(x[1]))[:n]


def _ans(intent, title, text, facts=(), used=(), follow=()):
    return {"intent": intent, "title": title, "answer": text, "facts": [{"label": l, "kobo": v} if isinstance(v, int) else {"label": l, "text": v} for l, v in facts],
            "used": [{"label": l, "route": r} for l, r in used], "followups": list(follow)}


def compare(db, q):
    ms = _months(q)
    t = clock.today().replace(day=1)
    if len(ms) >= 2:
        a, b = sorted(ms[:2])
    elif len(ms) == 1:
        b = ms[0]
        a = reports.add_months(b, -1)
    else:
        b, a = t, reports.add_months(t, -1)
    pa, pb = _pnl(db, a), _pnl(db, b)
    if not pa["income_kobo"] and not pa["cost_kobo"]:
        return _ans("compare", "Not enough to compare", f"There is nothing recorded for {_label(a)}, so there is nothing to compare {_label(b)} with.", used=[("All entries", "#/money")])
    dp = pb["profit_kobo"] - pa["profit_kobo"]
    si, sc = _swings(pa, pb, "income"), _swings(pa, pb, "costs")
    word = "better" if dp > 0 else "weaker" if dp < 0 else "the same"
    parts = [f"{_label(b)} was {word} than {_label(a)}: profit went from {{a}} to {{b}}."]
    facts = [(f"Profit {_label(a)}", pa["profit_kobo"]), (f"Profit {_label(b)}", pb["profit_kobo"]), (f"Income change", pb["income_kobo"] - pa["income_kobo"]), ("Cost change", pb["cost_kobo"] - pa["cost_kobo"])]
    if b == t:
        parts.append(f"Note that {_label(b)} is not over yet, so it may still catch up.")
    for name, d in si[:2]:
        parts.append(f"{'More' if d > 0 else 'Less'} income from {name} ({'+' if d > 0 else '−'}{{{name}}}).")
    for name, d in sc[:2]:
        parts.append(f"{'More' if d > 0 else 'Less'} spent on {name} ({'+' if d > 0 else '−'}{{{name}}}).")
    amounts = {"a": pa["profit_kobo"], "b": pb["profit_kobo"], **{n: abs(d) for n, d in si + sc}}
    return _ans("compare", f"{_label(b)} against {_label(a)}", " ".join(parts), facts, [("Month report", f"#/reports?m={b.year}-{b.month:02d}")], ["Who owes me the most?", "What are my biggest costs this month?"]) | {"amounts": amounts}


def debtors(db, q):
    by: dict[int, dict] = {}
    names = {p.id: p.name for p in db.scalars(select(Party))}
    for v in ledger.open_invoices(db, "receivable"):
        d = by.setdefault(v["party_id"], {"open": 0, "late": 0, "days": 0})
        d["open"] += v["open_kobo"]
        if v["status"] == "overdue":
            d["late"] += v["open_kobo"]
            d["days"] = max(d["days"], v["days_overdue"])
    if not by:
        return _ans("debtors", "Nobody owes you", "No customer owes you anything right now.", used=[("Customers", "#/people?tab=customers")])
    top = sorted(by.items(), key=lambda x: -x[1]["open"])[:5]
    total = sum(d["open"] for d in by.values())
    first = top[0]
    txt = f"{names.get(first[0], 'A customer')} owes you the most: {{top}}" + (f", of which {{late}} is {first[1]['days']} days late." if first[1]["late"] else ", and none of it is late yet.") + f" In total customers owe you {{total}}."
    return _ans("debtors", "Who owes you", txt, [(names.get(k, "?") + (f" ({v['days']}d late)" if v["late"] else ""), v["open"]) for k, v in top] + [("Total owed to you", total)],
                [("Customers", "#/people?tab=customers"), ("Money owed to you", "#/money?tab=owed")], ["Chase late payments"]) | {"amounts": {"top": first[1]["open"], "late": first[1]["late"], "total": total}}


def suppliers(db, q):
    names = {p.id: p.name for p in db.scalars(select(Party))}
    by: dict[int, int] = {}
    t = clock.today()
    soon = 0
    for v in ledger.open_invoices(db, "payable"):
        by[v["party_id"]] = by.get(v["party_id"], 0) + v["open_kobo"]
        if date.fromisoformat(v["due_date"]) <= t + timedelta(days=7):
            soon += v["open_kobo"]
    if not by:
        return _ans("suppliers", "You owe nobody", "You have no unpaid supplier bills.", used=[("Suppliers", "#/people?tab=suppliers")])
    top = sorted(by.items(), key=lambda x: -x[1])[:5]
    total = sum(by.values())
    return _ans("suppliers", "Who you owe", f"You owe suppliers {{total}} in all, and {{soon}} of it is due or late within a week. The biggest is {names.get(top[0][0], 'a supplier')}.",
                [(names.get(k, "?"), v) for k, v in top] + [("Due within 7 days", soon)], [("Suppliers", "#/people?tab=suppliers"), ("Bills you owe", "#/money?tab=owe")]) | {"amounts": {"total": total, "soon": soon}}


def afford(db, q):
    amt = _amount(q)
    if not amt and re.search(r"bills?|fortnight|rent|salar", q.lower()):
        c, t = _cash(db), clock.today()
        rc = sum(r["amount_kobo"] for r in recurring.due_within(db, 14))
        bills = sum(v["open_kobo"] for v in ledger.open_invoices(db, "payable") if date.fromisoformat(v["due_date"]) <= t + timedelta(days=14))
        ok = c >= rc + bills
        return _ans("afford", "Your next 2 weeks", ("Yes, your cash covers everything due in the next 2 weeks." if ok else "Not yet. Your cash is less than what falls due in the next 2 weeks, so you will need customers to pay or to delay something."),
                    [("Cash today", c), ("Bills due in 14 days", bills), ("Repeating costs in 14 days", rc), ("Left after paying them", c - rc - bills)], [("Bills you owe", "#/money?tab=owe"), ("Repeating costs", "#/home")], ["Who owes me the most?"])
    if not amt:
        return _ans("afford", "How much?", "Tell me the amount, for example: Can I afford a ₦300,000 stock order?", follow=["Can I afford ₦100,000 this week?"])
    cash = _cash(db)
    t = clock.today()
    rc = sum(r["amount_kobo"] for r in recurring.due_within(db, 14))
    bills = sum(v["open_kobo"] for v in ledger.open_invoices(db, "payable") if date.fromisoformat(v["due_date"]) <= t + timedelta(days=14))
    owed = sum(v["open_kobo"] for v in ledger.open_invoices(db, "receivable") if date.fromisoformat(v["due_date"]) <= t + timedelta(days=14))
    left = cash - amt - rc - bills
    if amt > cash:
        verdict, txt = "no", "Not from the cash you have today: it is more than your total balance."
    elif left >= 0:
        verdict, txt = "yes", "Yes. After it, you could still meet the bills and repeating costs due in the next 2 weeks without waiting for customers."
    elif left + owed >= 0:
        verdict, txt = "tight", "Only just. You can pay it, but you could not cover the next 2 weeks of bills unless customers pay what they owe you on time."
    else:
        verdict, txt = "risky", "It would leave you short for the next 2 weeks of bills even if every customer paid on time."
    return _ans("afford", "Can you afford it?", txt + " This is arithmetic on recorded money, not a forecast of new sales.",
                [("Cash today", cash), ("This purchase", amt), ("Bills due in 14 days", bills), ("Repeating costs in 14 days", rc), ("Left after all that", left), ("Customers due to pay in 14 days", owed)],
                [("Accounts", "#/money"), ("Bills you owe", "#/money?tab=owe"), ("Repeating costs", "#/home")], ["Who owes me the most?"]) | {"verdict": verdict}


def cash(db, q):
    bal = ledger.account_balances(db)
    from .models import Account
    accs = {a.id: a for a in db.scalars(select(Account).where(Account.active.is_(True)))}
    total = sum(bal.values())
    return _ans("cash", "Your money today", "Here is what you hold across your accounts right now: {total}.", [(accs[i].name, v) for i, v in bal.items() if i in accs] + [("Total", total)], [("Accounts", "#/money")],
                ["Can I afford ₦200,000 this week?"]) | {"amounts": {"total": total}}


def profit(db, q):
    ms = _months(q)
    m = ms[0] if ms else clock.today().replace(day=1)
    p = _pnl(db, m)
    if not p["income_kobo"] and not p["cost_kobo"]:
        return _ans("profit", "Nothing yet", f"Nothing is recorded for {_label(m)}.", used=[("All entries", "#/money")])
    word = "profit" if p["profit_kobo"] >= 0 else "loss"
    pct = f" That is {p['margin_pct']}% of what you sold." if p["margin_pct"] is not None else ""
    return _ans("profit", f"{_label(m)}", f"In {_label(m)} you sold {{inc}} and spent {{cost}}, a {word} of {{pr}}.{pct}", [("Sales and income", p["income_kobo"]), ("Costs", p["cost_kobo"]), (word.title(), p["profit_kobo"])],
                [("Month report", f"#/reports?m={m.year}-{m.month:02d}")], ["Why was this month weaker than last month?"]) | {"amounts": {"inc": p["income_kobo"], "cost": p["cost_kobo"], "pr": abs(p["profit_kobo"])}}


def costs(db, q):
    ms = _months(q)
    m = ms[0] if ms else clock.today().replace(day=1)
    p = _pnl(db, m)
    if not p["costs"]:
        return _ans("costs", "No costs", f"No costs are recorded for {_label(m)}.", used=[("All entries", "#/money")])
    top = p["costs"][:5]
    return _ans("costs", f"Costs in {_label(m)}", f"You spent {{tot}} in {_label(m)}. The biggest cost was {top[0]['name']} at {{big}}.", [(r["name"], r["kobo"]) for r in top] + [("All costs", p["cost_kobo"])],
                [("Month report", f"#/reports?m={m.year}-{m.month:02d}")]) | {"amounts": {"tot": p["cost_kobo"], "big": top[0]["kobo"]}}


INTENTS = [
    ("afford", r"afford|can i (buy|spend|pay|order)|enough (cash|money)|should i (buy|order)", afford),
    ("compare", r"\bwhy\b|weak|worse|better|compar|\bdrop|\bversus\b|\bvs\b|than|change", compare),
    ("debtors", r"who owes me|owe me|owing me|debtor|late customer|not paid me|customers? (owe|late)", debtors),
    ("suppliers", r"who do i owe|i owe|supplier|bills? (due|to pay)", suppliers),
    ("costs", r"cost|expense|spend|spent|spending", costs),
    ("profit", r"profit|loss|made|earn|sales|sold|income|revenue", profit),
    ("cash", r"cash|balance|how much (money|do i have)|bank", cash),
]


def ask(db: Session, question: str) -> dict:
    q = question.strip()[:300]
    if not q:
        return _ans("help", "Ask me anything", "Type a question about your business.", follow=suggestions(db)[:3])
    for _, pat, fn in INTENTS:
        if re.search(pat, q.lower()):
            return _fill(fn(db, q))
    return _ans("help", "I did not catch that", "I can answer about your cash, who owes you, who you owe, profit, costs, comparing two months, or whether you can afford something. Try one of these.",
                follow=suggestions(db)[:4])


def _fill(a: dict) -> dict:
    """Put formatted money into the sentence. Numbers come from `amounts`, computed above."""
    amounts = a.pop("amounts", {})
    txt = a["answer"]
    for k, v in amounts.items():
        txt = txt.replace("{" + k + "}", "₦{:,.2f}".format(v / 100).replace(".00", ""))
    a["answer"] = txt
    return a


def suggestions(db: Session) -> list[str]:
    out = []
    t = clock.today()
    if any(v["status"] == "overdue" for v in ledger.open_invoices(db, "receivable")):
        out.append("Who owes me the most?")
    if recurring.due_within(db, 7):
        out.append("Can I afford my bills this fortnight?")
    if any(date.fromisoformat(v["due_date"]) <= t + timedelta(days=7) for v in ledger.open_invoices(db, "payable")):
        out.append("Who do I owe?")
    out += ["Why was this month different from last month?", "How much cash do I have?", "What are my biggest costs this month?", "What was my profit last month?", "Can I afford ₦100,000 this week?"]
    return list(dict.fromkeys(out))[:6]
