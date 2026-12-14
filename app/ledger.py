"""The books: accounts, transactions, invoices, payments. All money is whole kobo."""
from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import and_, case, func, select
from sqlalchemy.orm import Session

from . import clock
from .errors import BusinessError
from .models import Branch, Account, Category, DayClose, Invoice, Party, Txn
from .security import audit

MAX_KOBO = 10**13          # one hundred billion naira: a typo guard
DEFAULT_CATEGORIES = [
    ("income", "Sales", "🛍️"), ("income", "Services", "🧰"), ("income", "Other income", "💵"),
    ("expense", "Stock and goods", "📦"), ("expense", "Rent", "🏠"), ("expense", "Salaries and wages", "👥"),
    ("expense", "Transport", "🚚"), ("expense", "Fuel and diesel", "⛽"), ("expense", "Electricity", "💡"),
    ("expense", "Internet and data", "📶"), ("expense", "Marketing", "📣"), ("expense", "Repairs", "🔧"),
    ("expense", "Bank charges", "🏦"), ("expense", "Taxes and levies", "🧾"), ("expense", "Supplies", "🧴"),
    ("expense", "Food and drinks", "🍲"), ("expense", "Other cost", "🧩"),
    ("owner", "Owner took money", "🙋"), ("owner", "Owner added money", "💼"),
]
def kobo(v) -> int:
    try:
        n = int(v)
    except (TypeError, ValueError):
        raise BusinessError("Enter a valid amount.")
    if n <= 0:
        raise BusinessError("The amount must be more than zero.")
    if n > MAX_KOBO:
        raise BusinessError("That amount looks too large. Check the zeros.")
    return n


ICON_HINTS = [("feed", "🌽"), ("ingredient", "🥬"), ("flour", "🌾"), ("gas", "🔥"), ("fuel", "⛽"), ("vaccine", "💉"), ("drug", "💊"), ("medical", "🩺"), ("fabric", "🧵"),
              ("seed", "🌱"), ("fertil", "🌿"), ("labour", "👷"), ("staff", "👥"), ("teacher", "🧑‍🏫"), ("software", "💻"), ("hosting", "🌐"), ("packag", "📦"), ("delivery", "🛵"),
              ("licen", "📜"), ("repair", "🔧"), ("equipment", "🛠️"), ("tool", "🛠️"), ("parts", "⚙️"), ("rent", "🏠"), ("egg", "🥚"), ("bird", "🐔"), ("fish", "🐟"), ("fees", "🎓"),
              ("membership", "🎟️"), ("room", "🛏️"), ("laundry", "🧺"), ("clean", "🧽"), ("drink", "🥤"), ("food", "🍲"), ("online", "🛍️"), ("ads", "📣"), ("insurance", "🛡️"),
              ("donation", "🙏"), ("offering", "🙏"), ("grant", "🎁"), ("contract", "📝"), ("rent received", "🏠"), ("sales", "🛍️"), ("jobs", "🧰"), ("income", "💵")]


def icon_for(name: str, kind: str) -> str:
    low = name.lower()
    for key, icon in ICON_HINTS:
        if key in low:
            return icon
    return "💰" if kind == "income" else "🧩"


def seed_categories(db: Session, business_type: str = "other") -> int:
    """The common categories, plus the ones this kind of business actually has. Never creates a duplicate name."""
    from . import btypes
    have = {c.name.lower() for c in db.scalars(select(Category))}
    extra = btypes.get(business_type) or {"income": [], "expense": []}
    added = 0
    rows = DEFAULT_CATEGORIES + [("income", n, icon_for(n, "income")) for n in extra["income"]] + [("expense", n, icon_for(n, "expense")) for n in extra["expense"]]
    for kind, name, icon in rows:
        if name.lower() in have:
            continue
        have.add(name.lower())
        db.add(Category(kind=kind, name=name, icon=icon))
        added += 1
    return added


def category_by_name(db: Session, name: str) -> Category | None:
    return db.scalar(select(Category).where(Category.name == name))


# ---------- balances ----------
def account_balances(db: Session) -> dict[int, int]:
    live = Txn.voided_at.is_(None)
    out: dict[int, int] = {}
    for a in db.scalars(select(Account)):
        out[a.id] = a.opening_kobo
    for aid, k, s in db.execute(select(Txn.account_id, Txn.kind, func.sum(Txn.amount_kobo)).where(live).group_by(Txn.account_id, Txn.kind)):
        out[aid] = out.get(aid, 0) + (s if k == "in" else -s)
    for aid, s in db.execute(select(Txn.to_account_id, func.sum(Txn.amount_kobo)).where(live, Txn.kind == "transfer").group_by(Txn.to_account_id)):
        if aid is not None:
            out[aid] = out.get(aid, 0) + s
    return out


def paid_map(db: Session, invoice_ids=None) -> dict[int, int]:
    q = select(Txn.invoice_id, func.sum(Txn.amount_kobo)).where(Txn.voided_at.is_(None), Txn.invoice_id.is_not(None))
    if invoice_ids is not None:
        q = q.where(Txn.invoice_id.in_(invoice_ids))
    return {i: s for i, s in db.execute(q.group_by(Txn.invoice_id))}


def invoice_view(inv: Invoice, paid: int, today: date | None = None) -> dict:
    today = today or clock.today()
    open_k = inv.total_kobo - paid
    if inv.voided_at:
        status = "void"
    elif open_k <= 0:
        status = "paid"
    elif inv.due_date < today:
        status = "overdue"
    elif paid > 0:
        status = "partial"
    else:
        status = "open"
    return {"id": inv.id, "kind": inv.kind, "number": inv.number, "party_id": inv.party_id, "party": inv.party.name if inv.party else "",
            "issue_date": inv.issue_date.isoformat(), "due_date": inv.due_date.isoformat(), "total_kobo": inv.total_kobo,
            "paid_kobo": paid, "open_kobo": max(open_k, 0), "status": status, "note": inv.note, "category_id": inv.category_id,
            "days_overdue": (today - inv.due_date).days if status == "overdue" else 0}


def open_invoices(db: Session, kind: str, party_id: int | None = None) -> list[dict]:
    q = select(Invoice).where(Invoice.kind == kind, Invoice.voided_at.is_(None))
    if party_id:
        q = q.where(Invoice.party_id == party_id)
    invs = list(db.scalars(q.order_by(Invoice.due_date, Invoice.id)))
    paid = paid_map(db, [i.id for i in invs]) if invs else {}
    views = [invoice_view(i, paid.get(i.id, 0)) for i in invs]
    return [v for v in views if v["open_kobo"] > 0]


def owed_totals(db: Session, kind: str) -> dict:
    views = open_invoices(db, kind)
    today = clock.today()
    by_party: dict[int, int] = {}
    for v in views:
        by_party[v["party_id"]] = by_party.get(v["party_id"], 0) + v["open_kobo"]
    return {"total": sum(v["open_kobo"] for v in views), "count": len(views), "parties": len(by_party),
            "overdue": sum(v["open_kobo"] for v in views if v["status"] == "overdue"),
            "overdue_parties": len({v["party_id"] for v in views if v["status"] == "overdue"}),
            "due_week": sum(v["open_kobo"] for v in views if today <= date.fromisoformat(v["due_date"]) <= today + timedelta(days=7)),
            "by_party": by_party}


# ---------- writes ----------
def _check_account(db: Session, aid: int) -> Account:
    a = db.get(Account, aid)
    if not a or not a.active:
        raise BusinessError("Choose where the money is (cash, bank or wallet).")
    return a


def _check_category(db: Session, cid: int | None, kind: str) -> None:
    if cid is None:
        return
    c = db.get(Category, cid)
    if not c or not c.active:
        raise BusinessError("That category does not exist.")
    allowed = {"in": ("income", "owner"), "out": ("expense", "owner"), "receivable": ("income",), "payable": ("expense",)}[kind]
    if c.kind not in allowed:
        raise BusinessError(f"'{c.name}' cannot be used here.")


def _check_date(d: date, allow_future_days: int = 0) -> date:
    if d > clock.today() + timedelta(days=allow_future_days):
        raise BusinessError("The date cannot be in the future.")
    if d < clock.today() - timedelta(days=366 * 5):
        raise BusinessError("That date is too far back.")
    return d


def branch_for(db: Session, user, explicit: int | None) -> int | None:
    """A person tied to a branch always records into it. Otherwise an owner or manager may choose one, or leave it blank."""
    if user is not None and getattr(user, "branch_id", None):
        return user.branch_id
    if explicit:
        b = db.get(Branch, explicit)
        if not b or not b.active:
            raise BusinessError("That branch does not exist.")
        return b.id
    return None


def add_txn(db: Session, user, *, kind: str, amount_kobo: int, account_id: int, date_: date | None = None, category_id: int | None = None,
            party_id: int | None = None, note: str = "", to_account_id: int | None = None, invoice_id: int | None = None, branch_id: int | None = None) -> Txn:
    if kind not in ("in", "out", "transfer"):
        raise BusinessError("Unknown kind of entry.")
    amount = kobo(amount_kobo)
    _check_account(db, account_id)
    if kind == "transfer":
        if not to_account_id or to_account_id == account_id:
            raise BusinessError("Choose a different account to move the money to.")
        _check_account(db, to_account_id)
        category_id = party_id = None
    else:
        _check_category(db, category_id, kind)
        to_account_id = None
    if party_id and not db.get(Party, party_id):
        raise BusinessError("That customer or supplier does not exist.")
    t = Txn(date=_check_date(date_ or clock.today()), kind=kind, amount_kobo=amount, account_id=account_id, to_account_id=to_account_id,
            category_id=category_id, party_id=party_id, invoice_id=invoice_id, note=(note or "").strip()[:200], created_by=user.id if user else None,
            branch_id=branch_for(db, user, branch_id) if kind != "transfer" else None)
    db.add(t)
    db.flush()
    audit(db, user.id if user else None, "txn.add", f"#{t.id} {kind} {amount}")
    return t


def next_number(db: Session, kind: str) -> str:
    prefix = "INV" if kind == "receivable" else "BILL"
    n = db.scalar(select(func.count(Invoice.id)).where(Invoice.kind == kind)) or 0
    return f"{prefix}-{n + 1:04d}"


def create_invoice(db: Session, user, *, kind: str, party_id: int, total_kobo: int, issue: date | None = None, due: date | None = None,
                   category_id: int | None = None, note: str = "", force: bool = False, branch_id: int | None = None) -> Invoice:
    if kind not in ("receivable", "payable"):
        raise BusinessError("Unknown kind of invoice.")
    total = kobo(total_kobo)
    party = db.get(Party, party_id)
    if not party or not party.active:
        raise BusinessError("Choose the customer or supplier.")
    if (kind == "receivable") != (party.kind == "customer"):
        raise BusinessError("Pick a customer for money owed to you, or a supplier for a bill you owe.")
    _check_category(db, category_id, kind)
    issue = _check_date(issue or clock.today())
    due = due or issue + timedelta(days=14)
    if due < issue:
        raise BusinessError("The due date cannot be before the date of the sale.")
    if kind == "receivable" and party.credit_limit_kobo > 0 and not force:
        owed = owed_totals(db, "receivable")["by_party"].get(party.id, 0)
        if owed + total > party.credit_limit_kobo:
            raise BusinessError(f"{party.name} would owe more than the limit of ₦{party.credit_limit_kobo // 100:,}. Raise the limit or confirm to continue.", "over_limit", 409)
    inv = Invoice(kind=kind, number=next_number(db, kind), party_id=party.id, issue_date=issue, due_date=due, total_kobo=total,
                  category_id=category_id, note=(note or "").strip()[:200], created_by=user.id if user else None, branch_id=branch_for(db, user, branch_id))
    db.add(inv)
    db.flush()
    audit(db, user.id if user else None, "invoice.add", f"{inv.number} {total}")
    return inv


def settle(db: Session, user, *, party_id: int, amount_kobo: int, account_id: int, date_: date | None = None, note: str = "", invoice_id: int | None = None) -> list[Txn]:
    """Record money received from a customer or paid to a supplier. Goes to the oldest bill first. Cannot overpay."""
    amount = kobo(amount_kobo)
    party = db.get(Party, party_id)
    if not party:
        raise BusinessError("That customer or supplier does not exist.")
    kind = "receivable" if party.kind == "customer" else "payable"
    invs = open_invoices(db, kind, party_id)
    if invoice_id:
        invs = [i for i in invs if i["id"] == invoice_id]
        if not invs:
            raise BusinessError("That invoice is already paid.")
    owed = sum(i["open_kobo"] for i in invs)
    if amount > owed:
        who = "owes" if kind == "receivable" else "is owed"
        raise BusinessError(f"{party.name} {who} only ₦{owed // 100:,.2f}. Enter that amount or less.", "overpay")
    out, left = [], amount
    for i in sorted(invs, key=lambda v: (v["due_date"], v["id"])):
        if left <= 0:
            break
        part = min(left, i["open_kobo"])
        out.append(add_txn(db, user, kind="in" if kind == "receivable" else "out", amount_kobo=part, account_id=account_id, date_=date_,
                           party_id=party_id, invoice_id=i["id"], note=note or f"Payment for {i['number']}"))
        left -= part
    return out


def void_txn(db: Session, user, txn_id: int) -> Txn:
    t = db.get(Txn, txn_id)
    if not t or t.voided_at:
        raise BusinessError("That entry was not found.", status=404)
    t.voided_at, t.voided_by = clock.utcnow(), user.id
    audit(db, user.id, "txn.void", f"#{t.id} {t.kind} {t.amount_kobo}")
    return t


def void_invoice(db: Session, user, invoice_id: int) -> Invoice:
    inv = db.get(Invoice, invoice_id)
    if not inv or inv.voided_at:
        raise BusinessError("That invoice was not found.", status=404)
    if paid_map(db, [inv.id]).get(inv.id, 0) > 0:
        raise BusinessError("Payments were already recorded against this. Undo those payments first.")
    inv.voided_at = clock.utcnow()
    audit(db, user.id, "invoice.void", inv.number)
    return inv


def txn_view(t: Txn, cats: dict, parties: dict, accts: dict) -> dict:
    c = cats.get(t.category_id)
    return {"id": t.id, "date": t.date.isoformat(), "kind": t.kind, "amount_kobo": t.amount_kobo, "account_id": t.account_id,
            "account": accts.get(t.account_id, ""), "to_account": accts.get(t.to_account_id, "") if t.to_account_id else "",
            "category_id": t.category_id, "category": c.name if c else ("Not sorted yet" if t.kind != "transfer" else "Moved between accounts"),
            "icon": c.icon if c else ("🔁" if t.kind == "transfer" else "❔"), "party_id": t.party_id,
            "party": parties.get(t.party_id, ""), "invoice_id": t.invoice_id, "note": t.note, "voided": bool(t.voided_at)}


def lookups(db: Session):
    return ({c.id: c for c in db.scalars(select(Category))}, {p.id: p.name for p in db.scalars(select(Party))}, {a.id: a.name for a in db.scalars(select(Account))})


def expected_in_till(db: Session, account_id: int) -> int:
    return account_balances(db).get(account_id, 0)


def close_day(db: Session, user, *, account_id: int, counted_kobo: int, d: date | None = None) -> dict:
    if counted_kobo is None or int(counted_kobo) < 0:
        raise BusinessError("Enter the cash you counted.")
    _check_account(db, account_id)
    d = d or clock.today()
    exp = expected_in_till(db, account_id)
    row = DayClose(date=d, account_id=account_id, expected_kobo=exp, counted_kobo=int(counted_kobo), by_user=user.id)
    db.add(row)
    audit(db, user.id, "day.close", f"{d} expected {exp} counted {counted_kobo}")
    return {"expected_kobo": exp, "counted_kobo": int(counted_kobo), "difference_kobo": int(counted_kobo) - exp}


def edit_txn(db: Session, user, txn_id: int, *, amount_kobo: int, account_id: int, date_: date, category_id: int | None, party_id: int | None, note: str) -> Txn:
    t = db.get(Txn, txn_id)
    if not t or t.voided_at:
        raise BusinessError("That entry was not found.", status=404)
    if t.kind == "transfer":
        raise BusinessError("Transfers cannot be edited. Delete it and move the money again.")
    if t.invoice_id:
        raise BusinessError("This is a payment against an invoice. Delete it and record the payment again so the balance stays right.")
    amount = kobo(amount_kobo)
    _check_account(db, account_id)
    _check_category(db, category_id, t.kind)
    if party_id and not db.get(Party, party_id):
        raise BusinessError("That customer or supplier does not exist.")
    before = f"{t.amount_kobo}@{t.date} acct{t.account_id} cat{t.category_id}"
    t.amount_kobo, t.account_id, t.date = amount, account_id, _check_date(date_)
    t.category_id, t.party_id, t.note = category_id, party_id, (note or "").strip()[:200]
    audit(db, user.id, "txn.edit", f"#{t.id} was {before}; now {amount}@{t.date} acct{account_id} cat{category_id}")
    return t
