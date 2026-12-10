"""Bank statement import: read a CSV, guess a category for each line from what the owner already does, flag duplicates."""
from __future__ import annotations

import csv
import io
import re
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import select
from sqlalchemy.orm import Session

from .errors import BusinessError
from .models import Category, Party, Txn

MAX_ROWS = 2000
HEAD = {
    "date": ("date", "transaction date", "trans date", "trans. date", "value date", "posting date", "txn date", "booking date"),
    "desc": ("description", "narration", "details", "particulars", "remarks", "transaction details", "reference", "narrative", "transaction description"),
    "debit": ("debit", "withdrawal", "withdrawals", "dr", "money out", "paid out", "debits", "amount debited"),
    "credit": ("credit", "deposit", "deposits", "cr", "money in", "paid in", "credits", "amount credited"),
    "amount": ("amount", "transaction amount", "value"),
}
STOP = set("the and for from with to of in on at by via ref trf transfer payment pmt nip web pos ussd mobile bank atm charge fee fees vat stamp duty".split())
RULES = [  # keyword -> category name hints, used only when the owner has a category like that and nothing was learned yet
    (r"airtime|\bdata\b|mtn|glo\b|airtel|9mobile|spectranet|smile|internet", "Internet and data"),
    (r"salary|wages|payroll", "Salaries and wages"),
    (r"\brent\b|landlord", "Rent"),
    (r"fuel|diesel|petrol|\bgas\b", "Fuel and diesel"),
    (r"uber|bolt|keke|transport|logistics|dispatch", "Transport"),
    (r"advert|facebook|instagram|promo|marketing|flyer", "Marketing"),
    (r"electric|nepa|ikedc|ekedc|phcn|power|prepaid", "Electricity"),
]
MON = {m: i + 1 for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split())}


def _tokens(text: str) -> list[str]:
    return [w for w in re.findall(r"[a-z]{3,}", (text or "").lower()) if w not in STOP]


def parse_date(s: str) -> date | None:
    s = (s or "").strip().split(" ")[0] if re.match(r"^\d{4}-\d{2}-\d{2}", (s or "").strip()) else (s or "").strip()
    if not s:
        return None
    for f in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d/%m/%y", "%d-%b-%Y", "%d %b %Y", "%d-%b-%y", "%d %B %Y", "%b %d, %Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    m = re.match(r"^(\d{1,2})[ -]([A-Za-z]{3})[a-z]*[ -](\d{2,4})", s)
    if m and m.group(2).lower() in MON:
        y = int(m.group(3)); y += 2000 if y < 100 else 0
        try:
            return date(y, MON[m.group(2).lower()], int(m.group(1)))
        except ValueError:
            return None
    return None


def parse_amount(s: str) -> int | None:
    """Naira text to kobo. Handles commas, currency marks, brackets and Dr/Cr suffixes. Returns signed kobo or None."""
    t = (s or "").strip()
    if not t:
        return None
    neg = t.startswith("(") and t.endswith(")") or t.startswith("-") or t.lower().endswith("dr")
    t = re.sub(r"(?i)(ngn|n|₦|dr|cr|[,\s()+-])", "", t)
    try:
        v = Decimal(t)
    except InvalidOperation:
        return None
    k = int((v * 100).to_integral_value())
    return -k if neg else k


def _norm(h: str) -> str:
    return re.sub(r"\s+", " ", (h or "").strip().lower())


def read_rows(text: str) -> list[dict]:
    text = text.lstrip("﻿")
    try:
        dialect = csv.Sniffer().sniff(text[:4000], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = [r for r in csv.reader(io.StringIO(text), dialect) if any(c.strip() for c in r)]
    hdr = None
    for i, r in enumerate(rows[:40]):
        names = [_norm(c) for c in r]
        hit = sum(1 for n in names if any(n in v for v in HEAD.values()))
        if hit >= 2 and any(n in HEAD["date"] for n in names):
            hdr = i
            break
    if hdr is None:
        raise BusinessError("I could not find the column titles. The file needs a Date column and either Debit and Credit columns or one Amount column.")
    names = [_norm(c) for c in rows[hdr]]
    col = {}
    for k, opts in HEAD.items():
        for j, n in enumerate(names):
            if n in opts and k not in col:
                col[k] = j
    if "date" not in col or ("amount" not in col and "debit" not in col and "credit" not in col):
        raise BusinessError("The file needs a Date column and either Debit and Credit columns or one Amount column.")
    out = []
    for n, r in enumerate(rows[hdr + 1:], start=hdr + 2):
        g = lambda k: r[col[k]].strip() if k in col and col[k] < len(r) else ""
        d = parse_date(g("date"))
        desc = g("desc") or " ".join(c.strip() for j, c in enumerate(r) if j not in col.values() and c.strip())[:200]
        deb, cre, amt = parse_amount(g("debit")), parse_amount(g("credit")), parse_amount(g("amount"))
        kind = k = None
        if deb and abs(deb) > 0:
            kind, k = "out", abs(deb)
        elif cre and abs(cre) > 0:
            kind, k = "in", abs(cre)
        elif amt:
            kind, k = ("out", abs(amt)) if amt < 0 else ("in", amt)
        out.append({"line": n, "date": d, "desc": desc, "kind": kind, "amount_kobo": k})
    return out


def _learn(db: Session):
    """What the owner has already filed: word -> category counts, per direction."""
    tok: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for t in db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.category_id.is_not(None), Txn.kind.in_(("in", "out")), Txn.invoice_id.is_(None))):
        for w in set(_tokens(t.note)):
            tok[(t.kind, w)][t.category_id] += 1
    return tok


def guess_category(kind: str, desc: str, cats: dict, by_name: dict, learn) -> tuple[int | None, str]:
    """Best category for one line: what the owner already did with similar words, then keyword rules."""
    score: Counter = Counter()
    for w in set(_tokens(desc)):
        c = learn.get((kind, w))
        if c:
            tot = sum(c.values())
            for k, n in c.items():
                score[k] += n / tot
    if score:
        k, sc = score.most_common(1)[0]
        if k in cats and sc >= 0.6 and cats[k].kind in (("income", "owner") if kind == "in" else ("expense", "owner")):
            return k, "learned"
    for pat, name in RULES:
        c = by_name.get(name.lower())
        if c and re.search(pat, desc.lower()) and c.kind == ("income" if kind == "in" else "expense"):
            return c.id, "rule"
    return None, ""


def preview(db: Session, text: str, account_id: int) -> dict:
    rows = read_rows(text)
    if len(rows) > MAX_ROWS:
        raise BusinessError(f"That file has {len(rows)} lines. Please import {MAX_ROWS} or fewer at a time.")
    cats = {c.id: c for c in db.scalars(select(Category).where(Category.active.is_(True)))}
    by_name = {c.name.lower(): c for c in cats.values()}
    parties = [(p.id, p.name) for p in db.scalars(select(Party)) if len(p.name) >= 3]
    learn = _learn(db)
    existing = Counter((t.date, t.kind, t.amount_kobo) for t in db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.account_id == account_id, Txn.kind.in_(("in", "out")))))
    ok, bad = [], []
    for r in rows:
        if r["date"] is None or r["kind"] is None:
            if r["date"] or r["desc"]:
                bad.append({"line": r["line"], "why": "no valid date" if r["date"] is None else "no amount"})
            continue
        key = (r["date"], r["kind"], r["amount_kobo"])
        dup = existing[key] > 0
        if dup:
            existing[key] -= 1
        cid, src = guess_category(r["kind"], r["desc"], cats, by_name, learn)
        pid = next((i for i, n in parties if n.lower() in r["desc"].lower()), None)
        ok.append({"line": r["line"], "date": r["date"].isoformat(), "desc": r["desc"][:200], "kind": r["kind"], "amount_kobo": r["amount_kobo"], "category_id": cid, "source": src, "party_id": pid, "duplicate": dup})
    return {"rows": ok, "skipped": bad[:20], "skipped_count": len(bad),
            "summary": {"count": len(ok), "duplicates": sum(1 for r in ok if r["duplicate"]), "unsorted": sum(1 for r in ok if r["category_id"] is None),
                        "in_kobo": sum(r["amount_kobo"] for r in ok if r["kind"] == "in"), "out_kobo": sum(r["amount_kobo"] for r in ok if r["kind"] == "out")}}


def reconcile(db: Session, text: str, account_id: int, slack_days: int = 2) -> dict:
    """Compare a bank statement with the books for one account. Matches one-to-one on kind, amount and a date within slack_days."""
    rows = [r for r in read_rows(text) if r["date"] is not None and r["kind"] is not None]
    if not rows:
        raise BusinessError("No readable lines in that statement. Check it has a date and an amount on each line.")
    if len(rows) > MAX_ROWS:
        raise BusinessError(f"That file has {len(rows)} lines. Please use {MAX_ROWS} or fewer.")
    lo, hi = min(r["date"] for r in rows), max(r["date"] for r in rows)
    books = list(db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.account_id == account_id, Txn.kind.in_(("in", "out")),
                                              Txn.date >= lo - timedelta(days=slack_days), Txn.date <= hi + timedelta(days=slack_days)).order_by(Txn.date, Txn.id)))
    used: set[int] = set()
    matched, missing = [], []
    for r in sorted(rows, key=lambda r: r["date"]):
        best = None
        for t in books:
            if t.id in used or t.kind != r["kind"] or t.amount_kobo != r["amount_kobo"]:
                continue
            gap = abs((t.date - r["date"]).days)
            if gap <= slack_days and (best is None or gap < best[0]):
                best = (gap, t)
        item = {"date": r["date"].isoformat(), "desc": r["desc"][:200], "kind": r["kind"], "amount_kobo": r["amount_kobo"]}
        if best:
            used.add(best[1].id)
            matched.append({**item, "txn_id": best[1].id, "days_apart": best[0]})
        else:
            missing.append(item)
    extra = [{"id": t.id, "date": t.date.isoformat(), "kind": t.kind, "amount_kobo": t.amount_kobo, "note": (t.note or "")[:120]}
             for t in books if t.id not in used and lo <= t.date <= hi]
    net = lambda L: sum(x["amount_kobo"] if x["kind"] == "in" else -x["amount_kobo"] for x in L)
    return {"from": lo.isoformat(), "to": hi.isoformat(), "matched": matched, "not_in_books": missing, "not_on_statement": extra,
            "summary": {"statement_lines": len(rows), "matched": len(matched), "not_in_books": len(missing), "not_on_statement": len(extra),
                        "not_in_books_net_kobo": net(missing), "not_on_statement_net_kobo": net(extra), "clean": not missing and not extra}}
