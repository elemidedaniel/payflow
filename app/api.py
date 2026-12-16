from __future__ import annotations

import csv
import io
import datetime as dt
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Query, Request, Response, Header
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .importer import safe_cell
from .version import VERSION
from . import briefing, stock, totp, advisor, intelligence, analytics, collections as collect, recurring, statements, btypes, clock, insights, ledger, reports, security
from .db import get_db
from .errors import BusinessError
from .models import Totp, Account, Category, Idempotency, Invoice, Party, Setting, Txn, User
from .security import audit, need, need_any

import os as _os
SECURE_COOKIES = _os.getenv("PAYFLOW_SECURE_COOKIES") == "1"
router = APIRouter(prefix="/api")


def setting(db: Session, key: str, default: str = "") -> str:
    row = db.get(Setting, key)
    return row.value if row else default


def put_setting(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row:
        row.value = value
    else:
        db.add(Setting(key=key, value=value))


def user_out(u: User) -> dict:
    return {"id": u.id, "name": u.name, "username": u.username, "role": u.role, "active": u.active, "branch_id": u.branch_id}


# ---------------- auth ----------------
class SetupIn(BaseModel):
    business: str = Field(min_length=2, max_length=80)
    owner_name: str = Field(min_length=2, max_length=80)
    username: str = Field(min_length=3, max_length=40)
    password: str
    business_type: str = "other"
    business_type_other: str = ""
    opening_cash_kobo: int = 0
    opening_bank_kobo: int = 0


class LoginIn(BaseModel):
    username: str = Field(max_length=60)
    password: str = Field(max_length=200)
    code: str = Field("", max_length=12)


@router.get("/business-types")
def business_types():
    return btypes.public()


@router.get("/auth/status")
def status(request: Request, db: Session = Depends(get_db)):
    import os

    from . import tenancy
    if getattr(request.state, "root", False):
        return {"version": VERSION, "root": True, "multi": True, "base_domain": tenancy.base_domain(), "needs_setup": False, "business": "", "demo": False, "type_icon": "🏪"}
    return {"version": VERSION, "multi": tenancy.multi(), "base_domain": tenancy.base_domain(), "needs_setup": (db.scalar(select(func.count(User.id))) or 0) == 0, "business": setting(db, "business"), "demo": os.getenv("PAYFLOW_DEMO") == "1",
            "mail": __import__("app.mailer", fromlist=["x"]).configured(),
            "type_icon": (btypes.get(setting(db, "business_type", "other")) or btypes.BY_KEY["other"])["icon"]}


@router.post("/auth/setup")
def setup(body: SetupIn, response: Response, request: Request, db: Session = Depends(get_db)):
    if getattr(request.state, "root", False):
        raise BusinessError("Choose your business address first.", "root", 400)
    u = _setup_business(db, body)
    response.set_cookie(security.COOKIE, security.start_session(db, u), httponly=True, samesite="strict", secure=SECURE_COOKIES, max_age=14 * 86400)
    return {"user": user_out(u)}


def _setup_business(db: Session, body: "SetupIn") -> User:
    if (db.scalar(select(func.count(User.id))) or 0) > 0:
        raise BusinessError("PayFlow is already set up.", "setup", 409)
    uname = body.username.strip().lower()
    security.check_password(body.password, "owner", uname)
    u = User(name=body.owner_name.strip(), username=uname, pw_hash=security.hash_pw(body.password), role="owner")
    db.add(u)
    put_setting(db, "business", body.business.strip())
    if not btypes.get(body.business_type):
        raise BusinessError("Choose the kind of business you run.")
    put_setting(db, "business_type", btypes.get(body.business_type)["key"])
    put_setting(db, "business_type_other", body.business_type_other.strip()[:60])
    ledger.seed_categories(db, body.business_type)
    for v in (body.opening_cash_kobo, body.opening_bank_kobo):
        if int(v) < 0 or int(v) > ledger.MAX_KOBO:
            raise BusinessError("Check the amounts you entered.")
    db.add(Account(name="Cash in hand", kind="cash", opening_kobo=int(body.opening_cash_kobo)))
    db.add(Account(name="Bank account", kind="bank", opening_kobo=int(body.opening_bank_kobo)))
    db.flush()
    security.audit(db, u.id, "setup", body.business)
    return u


@router.post("/auth/login")
def login(body: LoginIn, response: Response, db: Session = Depends(get_db)):
    u = security.login(db, body.username, body.password)
    t = db.get(Totp, u.id)
    if t and t.enabled:
        if not body.code.strip():
            raise BusinessError("Enter the 6-digit code from your authenticator app.", "totp_required", 401)
        st = totp.verify(t.secret, body.code, t.last_step)
        if st is None:
            security._fails.setdefault(f"{db.info.get('tenant', '')}:{body.username.strip().lower()}", []).append(clock.utcnow())
            raise BusinessError("That code is wrong or has expired. Try the next one.", "totp_wrong", 401)
        t.last_step = st
    security.audit(db, u.id, "login")
    response.set_cookie(security.COOKIE, security.start_session(db, u), httponly=True, samesite="strict", secure=SECURE_COOKIES, max_age=14 * 86400)
    return {"user": user_out(u)}


@router.get("/auth/2fa")
def twofa_status(user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    t = db.get(Totp, user.id)
    return {"enabled": bool(t and t.enabled)}


class CodeIn(BaseModel):
    code: str = Field("", max_length=12)
    password: str = Field("", max_length=200)


@router.post("/auth/2fa/start")
def twofa_start(user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    t = db.get(Totp, user.id)
    if t and t.enabled:
        raise BusinessError("Two-step sign-in is already on.")
    secret = totp.new_secret()
    if t:
        t.secret, t.last_step = secret, 0
    else:
        db.add(Totp(user_id=user.id, secret=secret, enabled=False))
    return {"secret": secret, "uri": totp.uri(secret, user.username)}


@router.post("/auth/2fa/enable")
def twofa_enable(body: CodeIn, user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    t = db.get(Totp, user.id)
    st = t and totp.verify(t.secret, body.code)
    if not t or st is None:
        raise BusinessError("That code did not match. Check the time on your phone and try the next code.")
    t.enabled, t.last_step = True, st
    security.audit(db, user.id, "2fa.on")
    return {"enabled": True}


@router.post("/auth/2fa/disable")
def twofa_disable(body: CodeIn, user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    t = db.get(Totp, user.id)
    if not t or not t.enabled:
        return {"enabled": False}
    if not security.verify_pw(body.password, user.pw_hash) or totp.verify(t.secret, body.code, t.last_step) is None:
        raise BusinessError("Enter your password and a current code to turn this off.", "forbidden", 403)
    db.delete(t)
    security.audit(db, user.id, "2fa.off")
    return {"enabled": False}


@router.post("/auth/logout")
def logout(request: Request, response: Response, db: Session = Depends(get_db)):
    t = request.cookies.get(security.COOKIE)
    if t:
        security.end_session(db, t)
    response.delete_cookie(security.COOKIE)
    return {"ok": True}


@router.get("/auth/me")
def me(user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    return {"user": user_out(user), "business": setting(db, "business"), "caps": sorted(security.CAPS.get(user.role, set()))}


# ---------------- setup data ----------------
@router.get("/meta")
def meta(user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    bal = ledger.account_balances(db)
    bt = btypes.get(setting(db, "business_type", "other")) or btypes.BY_KEY["other"]
    return {"business": setting(db, "business"), "business_type": {"key": bt["key"], "label": setting(db, "business_type_other") or bt["label"], "icon": bt["icon"]}, "today": clock.today().isoformat(),
            "accounts": [{"id": a.id, "name": a.name, "kind": a.kind, "active": a.active, **({"balance_kobo": bal.get(a.id, 0)} if "read" in security.CAPS[user.role] else {})} for a in db.scalars(select(Account).order_by(Account.id))],
            "categories": [{"id": c.id, "name": c.name, "kind": c.kind, "icon": c.icon, "active": c.active} for c in db.scalars(select(Category).order_by(Category.id))]}


class AccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: str = "bank"
    opening_kobo: int = 0


@router.post("/accounts")
def add_account(body: AccountIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    if body.kind not in ("cash", "bank", "wallet", "pos"):
        raise BusinessError("Choose cash, bank, wallet or POS.")
    a = Account(name=body.name.strip(), kind=body.kind, opening_kobo=int(body.opening_kobo))
    db.add(a)
    db.flush()
    security.audit(db, user.id, "account.add", a.name)
    return {"id": a.id}


@router.put("/accounts/{aid}")
def edit_account(aid: int, body: AccountIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    a = db.get(Account, aid)
    if not a:
        raise BusinessError("Not found.", status=404)
    a.name = body.name.strip()
    a.opening_kobo = int(body.opening_kobo)
    security.audit(db, user.id, "account.edit", a.name)
    return {"ok": True}


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    kind: str
    icon: str = ""


@router.post("/categories")
def add_category(body: CategoryIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    if body.kind not in ("income", "expense"):
        raise BusinessError("Choose income or cost.")
    name = body.name.strip()
    if not name:
        raise BusinessError("Give the category a name.")
    if db.scalar(select(Category).where(func.lower(Category.name) == name.lower())):
        raise BusinessError(f"You already have a category called {name}.")
    c = Category(name=name, kind=body.kind, icon=(body.icon or "").strip()[:8] or ledger.icon_for(name, body.kind))
    db.add(c)
    db.flush()
    security.audit(db, user.id, "category.add", c.name)
    return {"id": c.id, "name": c.name, "kind": c.kind, "icon": c.icon}


class BusinessIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    business_type: str
    business_type_other: str = ""


@router.put("/business")
def edit_business(body: BusinessIn, user: User = Depends(need("users")), db: Session = Depends(get_db)):
    if not btypes.get(body.business_type):
        raise BusinessError("Choose the kind of business you run.")
    put_setting(db, "business", body.name.strip())
    put_setting(db, "business_type", btypes.get(body.business_type)["key"])
    put_setting(db, "business_type_other", body.business_type_other.strip()[:60])
    added = ledger.seed_categories(db, body.business_type)
    security.audit(db, user.id, "business.edit", body.name)
    return {"ok": True, "categories_added": added}


class PasswordIn(BaseModel):
    current: str
    new: str


@router.post("/auth/password")
def change_password(body: PasswordIn, user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    if not security.verify_pw(body.current, user.pw_hash):
        raise BusinessError("Your current password is not right.", "login")
    security.check_password(body.new, user.role, user.username)
    user.pw_hash = security.hash_pw(body.new)
    security.audit(db, user.id, "password.change")
    return {"ok": True}


class ResetIn(BaseModel):
    password: str


@router.put("/users/{uid}/password")
def reset_password(uid: int, body: ResetIn, user: User = Depends(need("users")), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u or u.role == "owner":
        raise BusinessError("That person's password cannot be reset here.")
    security.check_password(body.password, u.role, u.username)
    u.pw_hash = security.hash_pw(body.password)
    security.audit(db, user.id, "password.reset", u.username)
    return {"ok": True}


# ---------------- people ----------------
class PartyIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: str
    phone: str = ""
    credit_limit_kobo: int = 0
    note: str = Field("", max_length=200)


def _party_rows(db: Session):
    recv, pay = ledger.owed_totals(db, "receivable"), ledger.owed_totals(db, "payable")
    late: dict[int, int] = {}
    for v in ledger.open_invoices(db, "receivable") + ledger.open_invoices(db, "payable"):
        if v["status"] == "overdue":
            late[v["party_id"]] = max(late.get(v["party_id"], 0), v["days_overdue"])
    out = []
    for p in db.scalars(select(Party).where(Party.active.is_(True)).order_by(Party.name)):
        owed = (recv if p.kind == "customer" else pay)["by_party"].get(p.id, 0)
        out.append({"id": p.id, "name": p.name, "kind": p.kind, "phone": p.phone, "credit_limit_kobo": p.credit_limit_kobo, "owed_kobo": owed, "days_overdue": late.get(p.id, 0), "note": p.note})
    return out


@router.get("/parties")
def parties(user: User = Depends(need_any("read", "till")), db: Session = Depends(get_db)):
    rows = _party_rows(db)
    if "read" not in security.CAPS[user.role]:
        rows = [{"id": r["id"], "name": r["name"], "kind": r["kind"]} for r in rows]
    return rows


@router.post("/parties")
def add_party(body: PartyIn, user: User = Depends(need_any("write", "till")), db: Session = Depends(get_db)):
    if body.kind not in ("customer", "supplier"):
        raise BusinessError("Choose customer or supplier.")
    name = body.name.strip()
    if db.scalar(select(Party).where(func.lower(Party.name) == name.lower(), Party.kind == body.kind, Party.active.is_(True))):
        raise BusinessError(f"You already have a {body.kind} called {name}.")
    p = Party(name=name, kind=body.kind, phone=body.phone.strip(), credit_limit_kobo=max(0, int(body.credit_limit_kobo)), note=body.note.strip()[:200])
    db.add(p)
    db.flush()
    security.audit(db, user.id, "party.add", p.name)
    return {"id": p.id, "name": p.name}


@router.put("/parties/{pid}")
def edit_party(pid: int, body: PartyIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    p = db.get(Party, pid)
    if not p:
        raise BusinessError("Not found.", status=404)
    p.name, p.phone, p.note = body.name.strip(), body.phone.strip(), body.note.strip()[:200]
    p.credit_limit_kobo = max(0, int(body.credit_limit_kobo))
    security.audit(db, user.id, "party.edit", p.name)
    return {"ok": True}


@router.get("/parties/{pid}")
def party_detail(pid: int, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    p = db.get(Party, pid)
    if not p:
        raise BusinessError("Not found.", status=404)
    kind = "receivable" if p.kind == "customer" else "payable"
    invs = list(db.scalars(select(Invoice).where(Invoice.party_id == pid, Invoice.voided_at.is_(None)).order_by(Invoice.issue_date.desc(), Invoice.id.desc())))
    paid = ledger.paid_map(db, [i.id for i in invs]) if invs else {}
    views = [ledger.invoice_view(i, paid.get(i.id, 0)) for i in invs]
    cats, parties_, an = ledger.lookups(db)
    txns = [ledger.txn_view(t, cats, parties_, an) for t in db.scalars(select(Txn).where(Txn.party_id == pid, Txn.voided_at.is_(None)).order_by(Txn.date.desc(), Txn.id.desc()).limit(60))]
    owed = sum(v["open_kobo"] for v in views)
    pay_days = []
    for t in db.execute(select(Txn.invoice_id, func.max(Txn.date)).where(Txn.party_id == pid, Txn.voided_at.is_(None), Txn.invoice_id.is_not(None)).group_by(Txn.invoice_id)):
        v = next((x for x in views if x["id"] == t[0] and x["status"] == "paid"), None)
        if v:
            pay_days.append((t[1] - date.fromisoformat(v["issue_date"])).days)
    return {"party": {"id": p.id, "name": p.name, "kind": p.kind, "phone": p.phone, "credit_limit_kobo": p.credit_limit_kobo, "note": p.note},
            "owed_kobo": owed, "invoices": views, "txns": txns, "kind": kind,
            "avg_days_to_pay": round(sum(pay_days) / len(pay_days)) if pay_days else None,
            "lifetime_kobo": sum(v["total_kobo"] for v in views)}


class SettleIn(BaseModel):
    amount_kobo: int
    account_id: int
    date: dt.date | None = None
    note: str = Field("", max_length=200)
    invoice_id: int | None = None


@router.post("/parties/{pid}/settle")
def settle(pid: int, body: SettleIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    rows = ledger.settle(db, user, party_id=pid, amount_kobo=body.amount_kobo, account_id=body.account_id, date_=body.date, note=body.note, invoice_id=body.invoice_id)
    return {"ok": True, "payments": len(rows)}


# ---------------- money ----------------
class TxnIn(BaseModel):
    kind: str
    amount_kobo: int
    account_id: int
    date: dt.date | None = None
    category_id: int | None = None
    party_id: int | None = None
    note: str = Field("", max_length=200)
    to_account_id: int | None = None
    branch_id: int | None = None


@router.post("/txns")
def add_txn(body: TxnIn, user: User = Depends(need_any("write", "till")), db: Session = Depends(get_db), idem: str | None = Header(None, alias="Idempotency-Key")):
    if idem:
        seen = db.get(Idempotency, idem[:64])
        if seen and seen.user_id == user.id:
            return {"id": seen.txn_id, "repeat": True}
    if "write" not in security.CAPS[user.role] and (body.kind != "in" or (body.date and body.date != clock.today())):
        raise BusinessError("Cashiers can record today's sales only.", "forbidden", 403)
    t = ledger.add_txn(db, user, kind=body.kind, amount_kobo=body.amount_kobo, account_id=body.account_id, date_=body.date, category_id=body.category_id,
                       party_id=body.party_id, note=body.note, to_account_id=body.to_account_id, branch_id=body.branch_id)
    if idem:
        db.add(Idempotency(key=idem[:64], txn_id=t.id, user_id=user.id))
    return {"id": t.id}


@router.get("/txns")
def list_txns(user: User = Depends(need_any("read", "till")), db: Session = Depends(get_db), kind: str | None = None, month: str | None = None,
              q: str | None = None, account_id: int | None = None, party_id: int | None = None, unsorted: bool = False, limit: int = Query(200, le=1000), today_only: bool = False):
    stmt = select(Txn).where(Txn.voided_at.is_(None))
    if "read" not in security.CAPS[user.role]:
        stmt = stmt.where(Txn.date == clock.today(), Txn.created_by == user.id)
    if today_only:
        stmt = stmt.where(Txn.date == clock.today())
    if kind:
        stmt = stmt.where(Txn.kind == kind)
    if month:
        s, e = reports.month_range(month)
        stmt = stmt.where(Txn.date >= s, Txn.date <= e)
    if account_id:
        stmt = stmt.where(Txn.account_id == account_id)
    if party_id:
        stmt = stmt.where(Txn.party_id == party_id)
    if unsorted:
        stmt = stmt.where(Txn.category_id.is_(None), Txn.kind.in_(("in", "out")), Txn.invoice_id.is_(None))
    rows = list(db.scalars(stmt.order_by(Txn.date.desc(), Txn.id.desc()).limit(limit)))
    cats, parties_, an = ledger.lookups(db)
    out = [ledger.txn_view(t, cats, parties_, an) for t in rows]
    if q:
        ql = q.lower()
        out = [t for t in out if ql in (t["note"] + " " + t["category"] + " " + t["party"] + " " + str(t["amount_kobo"] // 100)).lower()]
    return out


@router.delete("/txns/{tid}")
def void_txn(tid: int, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    ledger.void_txn(db, user, tid)
    return {"ok": True}


class SortIn(BaseModel):
    category_id: int


@router.put("/txns/{tid}/category")
def sort_txn(tid: int, body: SortIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    t = db.get(Txn, tid)
    if not t or t.voided_at or t.kind == "transfer":
        raise BusinessError("That entry was not found.", status=404)
    ledger._check_category(db, body.category_id, t.kind)
    t.category_id = body.category_id
    security.audit(db, user.id, "txn.sort", f"#{t.id}")
    return {"ok": True}


class InvoiceIn(BaseModel):
    kind: str
    party_id: int
    total_kobo: int
    issue_date: dt.date | None = None
    due_date: dt.date | None = None
    category_id: int | None = None
    note: str = Field("", max_length=200)
    force: bool = False
    branch_id: int | None = None


@router.post("/invoices")
def add_invoice(body: InvoiceIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    inv = ledger.create_invoice(db, user, kind=body.kind, party_id=body.party_id, total_kobo=body.total_kobo, issue=body.issue_date, due=body.due_date,
                                category_id=body.category_id, note=body.note, force=body.force, branch_id=body.branch_id)
    return {"id": inv.id, "number": inv.number}


@router.get("/invoices")
def list_invoices(user: User = Depends(need("read")), db: Session = Depends(get_db), kind: str = "receivable", status: str | None = None):
    invs = list(db.scalars(select(Invoice).where(Invoice.kind == kind, Invoice.voided_at.is_(None)).order_by(Invoice.due_date, Invoice.id)))
    paid = ledger.paid_map(db, [i.id for i in invs]) if invs else {}
    views = [ledger.invoice_view(i, paid.get(i.id, 0)) for i in invs]
    if status == "open":
        views = [v for v in views if v["open_kobo"] > 0]
    return views


@router.delete("/invoices/{iid}")
def void_invoice(iid: int, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    ledger.void_invoice(db, user, iid)
    return {"ok": True}


class CloseIn(BaseModel):
    account_id: int
    counted_kobo: int


@router.post("/close")
def close(body: CloseIn, user: User = Depends(need_any("write", "till")), db: Session = Depends(get_db)):
    return ledger.close_day(db, user, account_id=body.account_id, counted_kobo=body.counted_kobo)


@router.get("/close/expected")
def close_expected(account_id: int, user: User = Depends(need_any("write", "till")), db: Session = Depends(get_db)):
    return {"expected_kobo": ledger.expected_in_till(db, account_id)}


@router.get("/till")
def till(user: User = Depends(need("till")), db: Session = Depends(get_db)):
    today = clock.today()
    rows = list(db.scalars(select(Txn).where(Txn.voided_at.is_(None), Txn.date == today, Txn.created_by == user.id, Txn.kind == "in").order_by(Txn.id.desc())))
    cats, parties_, an = ledger.lookups(db)
    return {"total_kobo": sum(t.amount_kobo for t in rows), "count": len(rows), "items": [ledger.txn_view(t, cats, parties_, an) for t in rows]}


# ---------------- reports ----------------
@router.get("/reports/home")
def r_home(user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return reports.home(db)


@router.get("/reports/cashflow")
def r_cashflow(period: str = "w", user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return analytics.cashflow(db, period)


@router.get("/reports/analytics")
def r_analytics(user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return analytics.analytics(db)


@router.get("/reports/pnl")
def r_pnl(month: str | None = None, branch: int | None = None, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    s, e = reports.month_range(month)
    p = reports.pnl(db, s, e, branch)
    ps = reports.add_months(s, -1)
    p["prev"] = {k: v for k, v in reports.pnl(db, ps, reports.month_range(f"{ps.year}-{ps.month:02d}")[1], branch).items() if k.endswith("_kobo")}
    p["label"] = f"{reports.MONTHS[s.month - 1]} {s.year}"
    p["month"] = f"{s.year}-{s.month:02d}"
    return p


@router.get("/reports/trend")
def r_trend(months: int = Query(6, ge=2, le=24), user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return reports.trend(db, months)


@router.get("/reports/insights")
def r_insights(user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return insights.findings(db)


@router.get("/reports/share")
def r_share(month: str | None = None, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return reports.share_card(db, month, setting(db, "business"))


@router.get("/export/transactions.csv")
def export_csv(month: str | None = None, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    stmt = select(Txn).where(Txn.voided_at.is_(None)).order_by(Txn.date, Txn.id)
    if month:
        s, e = reports.month_range(month)
        stmt = stmt.where(Txn.date >= s, Txn.date <= e)
    cats, parties_, an = ledger.lookups(db)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Date", "Type", "Amount (NGN)", "Account", "Category", "Customer or supplier", "Invoice", "Note"])
    invs = {i.id: i.number for i in db.scalars(select(Invoice))}
    for t in db.scalars(stmt):
        v = ledger.txn_view(t, cats, parties_, an)
        w.writerow([safe_cell(x) for x in (v["date"], {"in": "Money in", "out": "Money out", "transfer": "Moved"}[t.kind], f"{t.amount_kobo / 100:.2f}", v["account"], v["category"], v["party"], invs.get(t.invoice_id, ""), t.note)])
    return PlainTextResponse(buf.getvalue(), headers={"content-disposition": f"attachment; filename=payflow-{month or 'all'}.csv"}, media_type="text/csv")


# ---------------- team ----------------
class UserIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    username: str = Field(min_length=3, max_length=40)
    password: str
    role: str


@router.get("/users")
def users(user: User = Depends(need("users")), db: Session = Depends(get_db)):
    return [user_out(u) for u in db.scalars(select(User).order_by(User.id))]


@router.post("/users")
def add_user(body: UserIn, user: User = Depends(need("users")), db: Session = Depends(get_db)):
    if body.role not in ("manager", "cashier", "accountant"):
        raise BusinessError("Choose manager, cashier or accountant.")
    uname = body.username.strip().lower()
    if db.scalar(select(User).where(User.username == uname)):
        raise BusinessError("That username is taken.")
    security.check_password(body.password, body.role, uname)
    u = User(name=body.name.strip(), username=uname, pw_hash=security.hash_pw(body.password), role=body.role)
    db.add(u)
    db.flush()
    security.audit(db, user.id, "user.add", f"{uname} {body.role}")
    return user_out(u)


@router.delete("/users/{uid}")
def deactivate(uid: int, user: User = Depends(need("users")), db: Session = Depends(get_db)):
    u = db.get(User, uid)
    if not u or u.role == "owner":
        raise BusinessError("That person cannot be removed.")
    u.active = False
    security.audit(db, user.id, "user.off", u.username)
    return {"ok": True}


# ---------------- statement import ----------------
class ImportPreviewIn(BaseModel):
    account_id: int
    csv_text: str = Field(max_length=3_000_000)


@router.post("/import/preview")
def import_preview(body: ImportPreviewIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    ledger._check_account(db, body.account_id)
    return statements.preview(db, body.csv_text, body.account_id)


@router.post("/import/reconcile")
def import_reconcile(body: ImportPreviewIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    ledger._check_account(db, body.account_id)
    return statements.reconcile(db, body.csv_text, body.account_id)


class ImportRow(BaseModel):
    date: dt.date
    kind: str
    amount_kobo: int
    category_id: int | None = None
    party_id: int | None = None
    note: str = Field("", max_length=200)


class ImportCommitIn(BaseModel):
    account_id: int
    rows: list[ImportRow] = Field(max_length=statements.MAX_ROWS)


@router.post("/import/commit")
def import_commit(body: ImportCommitIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    if not body.rows:
        raise BusinessError("There is nothing to import.")
    n = 0
    for i, r in enumerate(body.rows, 1):
        if r.kind not in ("in", "out"):
            raise BusinessError(f"Line {i}: unknown kind of entry.")
        try:
            ledger.add_txn(db, user, kind=r.kind, amount_kobo=r.amount_kobo, account_id=body.account_id, date_=r.date, category_id=r.category_id, party_id=r.party_id, note=r.note)
        except BusinessError as e:
            raise BusinessError(f"Line {i}: {e.message}") from e
        n += 1
    security.audit(db, user.id, "import", f"{n} entries into account {body.account_id}")
    return {"imported": n}


# ---------------- repeating costs ----------------
class RecurIn(BaseModel):
    name: str
    amount_kobo: int
    frequency: str
    next_date: dt.date
    category_id: int | None = None
    account_id: int | None = None
    party_id: int | None = None


@router.get("/recurring")
def recur_list(user: User = Depends(need("read")), db: Session = Depends(get_db)):
    t = clock.today()
    items = [recurring.view(r, t) for r in recurring.active(db)]
    return {"items": items, "due_14_kobo": sum(i["amount_kobo"] for i in items if i["days_until"] <= 14)}


@router.post("/recurring")
def recur_add(body: RecurIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    r = recurring.create(db, user, **body.model_dump())
    return recurring.view(r)


@router.put("/recurring/{rid}")
def recur_edit(rid: int, body: RecurIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    r = db.get(recurring.Recurring, rid)
    if not r or not r.active:
        raise BusinessError("That repeating cost does not exist.", "not_found", 404)
    recurring._check(db, body.name, body.amount_kobo, body.frequency, body.category_id, body.account_id)
    r.name, r.amount_kobo, r.frequency, r.next_date, r.anchor_day = body.name.strip()[:80], body.amount_kobo, body.frequency, body.next_date, body.next_date.day
    r.category_id, r.account_id, r.party_id = body.category_id, body.account_id, body.party_id
    return recurring.view(r)


@router.delete("/recurring/{rid}")
def recur_stop(rid: int, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    r = db.get(recurring.Recurring, rid)
    if r:
        r.active = False
        security.audit(db, user.id, "recurring.stop", r.name)
    return {"ok": True}


class RecurPayIn(BaseModel):
    account_id: int
    amount_kobo: int | None = None
    date: dt.date | None = None


@router.post("/recurring/{rid}/pay")
def recur_pay(rid: int, body: RecurPayIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    r = db.get(recurring.Recurring, rid)
    if not r or not r.active:
        raise BusinessError("That repeating cost does not exist.", "not_found", 404)
    t = recurring.pay(db, user, r, account_id=body.account_id, amount_kobo=body.amount_kobo, on=body.date)
    return {"txn_id": t.id, **recurring.view(r)}


@router.post("/recurring/{rid}/skip")
def recur_skip(rid: int, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    r = db.get(recurring.Recurring, rid)
    if not r or not r.active:
        raise BusinessError("That repeating cost does not exist.", "not_found", 404)
    r.next_date = recurring.advance(r, r.next_date)
    return recurring.view(r)


# ---------------- collections ----------------
@router.get("/collections")
def collections_queue(user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return collect.queue(db)


class ReminderIn(BaseModel):
    amount_kobo: int = 0
    channel: str = "whatsapp"


@router.post("/parties/{pid}/reminded")
def party_reminded(pid: int, body: ReminderIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    if not db.get(Party, pid):
        raise BusinessError("That customer does not exist.", "not_found", 404)
    collect.log(db, user, pid, body.amount_kobo, body.channel)
    return {"ok": True}


# ---------------- ask ----------------
class AskIn(BaseModel):
    question: str = Field(max_length=300)


@router.post("/ask")
def ask_payflow(body: AskIn, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return advisor.ask(db, body.question)


@router.get("/ask/suggestions")
def ask_suggestions(user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return {"items": advisor.suggestions(db)}


# ---------------- backup (owner only) ----------------
@router.get("/backup")
def download_backup(user: User = Depends(need("users")), db: Session = Depends(get_db)):
    import tempfile
    from pathlib import Path

    from fastapi.responses import FileResponse
    from starlette.background import BackgroundTask

    from . import backup
    tmp = Path(tempfile.mkdtemp()) / backup.default_name()
    try:
        backup.make(tmp)
    except (RuntimeError, FileNotFoundError) as e:
        raise BusinessError(str(e))
    security.audit(db, user.id, "backup.download")
    return FileResponse(tmp, filename=tmp.name, media_type="application/octet-stream", background=BackgroundTask(lambda: (tmp.unlink(missing_ok=True), tmp.parent.rmdir())))


# ---------------- what-if, watch-dog, scores ----------------
class ScenarioIn(BaseModel):
    delay_days: int = Field(0, ge=0, le=120)
    party_id: int | None = None
    party_delay_days: int = Field(0, ge=0, le=120)
    extra_monthly_kobo: int = Field(0, ge=0, le=ledger.MAX_KOBO)
    one_off_kobo: int = Field(0, ge=0, le=ledger.MAX_KOBO)
    one_off_week: int = Field(0, ge=0, le=11)
    sales_per_week_kobo: int = Field(0, ge=0, le=ledger.MAX_KOBO)


@router.post("/scenario")
def scenario(body: ScenarioIn, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return intelligence.scenario(db, body.model_dump())


@router.get("/watch")
def watch(user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return {"anomalies": intelligence.anomalies(db)}


@router.get("/scores")
def scores(kind: str = "customer", user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return {"items": intelligence.scores(db, "supplier" if kind == "supplier" else "customer")}


# ---------------- activity log (owner only) ----------------
AUDIT_WORDS = {"assistant.sort": "Approved sorting of entries", "assistant.chase": "Approved a payment reminder", "assistant.settings": "Changed assistant settings", "login": "Signed in", "setup": "Set up the business", "txn.sort": "Sorted an entry", "import": "Imported a statement", "backup.download": "Downloaded a backup",
               "password.change": "Changed a password", "password.reset": "Reset a password", "party.add": "Added a person", "party.edit": "Edited a person",
               "account.add": "Added an account", "account.edit": "Edited an account", "category.add": "Added a category", "business.edit": "Edited business details"}


@router.get("/audit")
def audit_log(limit: int = Query(100, ge=1, le=500), user: User = Depends(need("users")), db: Session = Depends(get_db)):
    from .models import Audit
    names = {u.id: u.name for u in db.scalars(select(User))}
    rows = db.scalars(select(Audit).order_by(Audit.id.desc()).limit(limit))
    return {"items": [{"id": a.id, "at": a.at.isoformat() + "Z", "who": names.get(a.user_id, "System"), "action": a.action, "what": AUDIT_WORDS.get(a.action, a.action.replace(".", " ").capitalize()), "detail": a.detail} for a in rows]}


# ---------------- VAT estimate ----------------
class VatIn(BaseModel):
    registered: bool
    rate_pct: float = Field(7.5, ge=0, le=30)
    prices_include_vat: bool = True


def _vat_cfg(db):
    return {"registered": setting(db, "vat_registered") == "1", "rate_pct": float(setting(db, "vat_rate", "7.5") or 7.5), "prices_include_vat": setting(db, "vat_inclusive", "1") == "1"}


@router.put("/vat/settings")
def vat_settings(body: VatIn, user: User = Depends(need("users")), db: Session = Depends(get_db)):
    put_setting(db, "vat_registered", "1" if body.registered else "")
    put_setting(db, "vat_rate", str(body.rate_pct))
    put_setting(db, "vat_inclusive", "1" if body.prices_include_vat else "")
    security.audit(db, user.id, "vat.settings", f"registered={body.registered} rate={body.rate_pct}")
    return _vat_cfg(db)


@router.get("/vat")
def vat(month: str | None = None, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    cfg = _vat_cfg(db)
    s, e = reports.month_range(month)
    p = reports.pnl(db, s, e)
    inc = p["income_kobo"]
    r = cfg["rate_pct"] / 100
    out = round(inc * r / (1 + r)) if cfg["prices_include_vat"] else round(inc * r)
    due = reports.add_months(s, 1).replace(day=21)
    return {**cfg, "month": f"{s.year}-{s.month:02d}", "label": f"{reports.MONTHS[s.month - 1]} {s.year}", "sales_kobo": inc, "output_vat_kobo": out if cfg["registered"] else 0,
            "due_date": due.isoformat(), "days_to_due": (due - clock.today()).days,
            "note": "An estimate of the VAT included in your sales. Subtract VAT you paid on purchases that have proper VAT invoices; your accountant or the tax office confirms the final figure. Returns are normally due by the 21st of the next month."}


@router.get("/integrity")
def integrity_check(user: User = Depends(need("users")), db: Session = Depends(get_db)):
    from . import integrity
    p = integrity.check(db)
    return {"ok": not p, "problems": p}


# ---------------- edit an entry, briefing, staff, checklist ----------------
class TxnEditIn(BaseModel):
    amount_kobo: int
    account_id: int
    date: dt.date
    category_id: int | None = None
    party_id: int | None = None
    note: str = Field("", max_length=200)


@router.put("/txns/{tid}")
def edit_txn(tid: int, body: TxnEditIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    ledger.edit_txn(db, user, tid, amount_kobo=body.amount_kobo, account_id=body.account_id, date_=body.date, category_id=body.category_id, party_id=body.party_id, note=body.note)
    return {"ok": True}


@router.get("/digest")
def digest(user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return briefing.digest(db)


@router.get("/reports/staff")
def staff_day(day: dt.date | None = None, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    return briefing.staff_day(db, day or clock.today())


@router.get("/onboarding")
def onboarding(user: User = Depends(need("users")), db: Session = Depends(get_db)):
    return briefing.onboarding(db)


# ---------------- products and stock ----------------
class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    unit: str = Field("pcs", max_length=16)
    cost_kobo: int = Field(0, ge=0)
    price_kobo: int = Field(0, ge=0)
    reorder_level: int = Field(0, ge=0)
    opening_qty: int = Field(0, ge=0)
    barcode: str | None = Field(None, max_length=40)


@router.get("/products")
def products(user: User = Depends(need_any("read", "till")), db: Session = Depends(get_db)):
    d = stock.listing(db)
    if "read" not in security.CAPS[user.role]:     # the till sees what it can sell, not the costs and profit
        d = {"items": [{k: i[k] for k in ("id", "name", "unit", "price_kobo", "qty", "status", "barcode")} for i in d["items"]], "summary": {}}
    return d


@router.post("/products")
def product_add(body: ProductIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    return {"id": stock.save(db, user, None, name=body.name, unit=body.unit, cost_kobo=body.cost_kobo, price_kobo=body.price_kobo, reorder_level=body.reorder_level, opening_qty=body.opening_qty, barcode=body.barcode).id}


@router.put("/products/{pid}")
def product_edit(pid: int, body: ProductIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    stock.save(db, user, pid, name=body.name, unit=body.unit, cost_kobo=body.cost_kobo, price_kobo=body.price_kobo, reorder_level=body.reorder_level, barcode=body.barcode)
    return {"ok": True}


@router.delete("/products/{pid}")
def product_remove(pid: int, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    stock.retire(db, user, pid)
    return {"ok": True}


class SellIn(BaseModel):
    qty: int
    account_id: int
    party_id: int | None = None
    price_kobo: int | None = Field(None, ge=1)


@router.post("/products/{pid}/sell")
def product_sell(pid: int, body: SellIn, user: User = Depends(need_any("write", "till")), db: Session = Depends(get_db)):
    if "write" not in security.CAPS[user.role] and body.price_kobo is not None:
        raise BusinessError("Cashiers sell at the listed price.", "forbidden", 403)
    return stock.sell(db, user, pid, body.qty, account_id=body.account_id, party_id=body.party_id, price_kobo=body.price_kobo)


class RestockIn(BaseModel):
    qty: int
    unit_cost_kobo: int | None = Field(None, ge=0)
    account_id: int | None = None


@router.post("/products/{pid}/restock")
def product_restock(pid: int, body: RestockIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    return stock.restock(db, user, pid, body.qty, unit_cost_kobo=body.unit_cost_kobo, account_id=body.account_id)


class AdjustIn(BaseModel):
    delta: int
    note: str = Field("", max_length=120)


@router.post("/products/{pid}/adjust")
def product_adjust(pid: int, body: AdjustIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    return stock.adjust(db, user, pid, body.delta, body.note)


# ---------------- many businesses on one site ----------------
import hashlib as _hl
import secrets as _sec
from datetime import timedelta as _td

_signups: dict[str, list] = {}


class TenantIn(SetupIn):
    slug: str = Field(max_length=40)
    agree: bool = False


def _root_only(request: Request):
    from . import tenancy
    if not tenancy.multi() or not getattr(request.state, "root", False):
        raise BusinessError("This is only available on the main PayFlow address.", "not_root", 404)


@router.get("/tenants/check")
def tenant_check(slug: str, request: Request):
    from . import tenancy
    _root_only(request)
    try:
        s = tenancy.check_slug(slug)
    except BusinessError as e:
        return {"ok": False, "reason": e.message}
    taken = tenancy.exists(s)
    return {"ok": not taken, "slug": s, "reason": "That address is taken." if taken else "", "url": f"https://{s}.{tenancy.base_domain()}"}


@router.post("/tenants")
def tenant_create(body: TenantIn, request: Request):
    from . import tenancy
    _root_only(request)
    if not body.agree:
        raise BusinessError("Please agree to the Terms of Use and Privacy Policy to create your business.", "agree_required", 422)
    ip = (request.headers.get("x-forwarded-for") or (request.client.host if request.client else "")).split(",")[0].strip()
    now = clock.utcnow()
    recent = [t for t in _signups.get(ip, []) if now - t < _td(hours=1)]
    if len(recent) >= 5:
        raise BusinessError("Too many new businesses from this connection. Please try again later.", "slow_down", 429)
    slug = tenancy.check_slug(body.slug)
    tenancy.create(slug)
    try:
        with tenancy.session_factory(slug)() as tdb:
            owner = _setup_business(tdb, body)
            from . import billing as _billing
            _billing.start_trial(tdb)
            from . import legal as _legal
            put_setting(tdb, "terms.accepted", f"{_legal.VERSION}|{now.isoformat()}")
            token = _sec.token_urlsafe(24)
            put_setting(tdb, "enter_token", _hl.sha256(token.encode()).hexdigest() + "|" + (now + _td(minutes=15)).isoformat())
            tdb.commit()
            name = owner.name
    except Exception:
        tenancy.destroy(slug)
        raise
    _signups[ip] = recent + [now]
    base = tenancy.base_domain()
    return {"slug": slug, "url": f"https://{slug}.{base}", "enter": f"https://{slug}.{base}/#/enter?t={token}", "owner": name}


class EnterIn(BaseModel):
    token: str = Field(max_length=80)


@router.post("/auth/enter")
def enter_with_token(body: EnterIn, response: Response, db: Session = Depends(get_db)):
    """Sign the new owner in once, straight after creating the business, so they do not retype the password."""
    raw = setting(db, "enter_token")
    put_setting(db, "enter_token", "")
    ok = False
    if raw and "|" in raw:
        h, exp = raw.split("|", 1)
        ok = _hl.sha256(body.token.encode()).hexdigest() == h and clock.utcnow().isoformat() < exp
    if not ok:
        raise BusinessError("That link has expired. Please sign in with your username and password.", "expired", 401)
    u = db.scalar(select(User).where(User.role == "owner").order_by(User.id))
    response.set_cookie(security.COOKIE, security.start_session(db, u), httponly=True, samesite="strict", secure=SECURE_COOKIES, max_age=14 * 86400)
    security.audit(db, u.id, "login", "first sign-in after creating the business")
    return {"user": user_out(u)}


# ---------------- Assistant ----------------
from . import assistant as _assistant


class AssistantSettingsIn(BaseModel):
    agents: dict[str, bool] | None = None
    groq_key: str | None = Field(None, max_length=200)


@router.get("/assistant")
def assistant_inbox(user: User = Depends(need("write")), db: Session = Depends(get_db)):
    _assistant.run_if_due(db)
    db.commit()
    return {**_assistant.inbox(db), "settings": _assistant.settings_out(db)}


@router.post("/assistant/run")
def assistant_run(user: User = Depends(need("write")), db: Session = Depends(get_db)):
    made = _assistant.run(db)
    db.commit()
    return {"made": made, **_assistant.inbox(db), "settings": _assistant.settings_out(db)}


class DecideIn(BaseModel):
    skip_ids: list[int] = Field(default_factory=list, max_length=100)


@router.post("/assistant/{pid}/{action}")
def assistant_decide(pid: int, action: str, body: DecideIn | None = None, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    if action not in ("approve", "skip"):
        raise BusinessError("Unknown action.", "bad_request", 400)
    res = _assistant.decide(db, user, pid, action, body.skip_ids if body else None)
    db.commit()
    return res


@router.put("/assistant/settings")
def assistant_settings(body: AssistantSettingsIn, user: User = Depends(need("users")), db: Session = Depends(get_db)):
    _assistant.save_settings(db, body.agents, body.groq_key)
    audit(db, user.id, "assistant.settings", "key changed" if body.groq_key is not None else "agents changed")
    db.commit()
    return _assistant.settings_out(db)


@router.post("/assistant/test-key")
def assistant_test_key(user: User = Depends(need("users")), db: Session = Depends(get_db)):
    ok, msg = _assistant.test_key(db)
    return {"ok": ok, "message": msg}


@router.get("/assistant/count")
def assistant_count(user: User = Depends(need("write")), db: Session = Depends(get_db)):
    return {"pending": _assistant.pending_count(db)}


class CaptureIn(BaseModel):
    text: str = Field(..., min_length=3, max_length=300)


@router.post("/capture")
def capture_text(body: CaptureIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    from . import capture
    r = capture.read(db, body.text)
    db.commit()  # records AI usage
    return r


# ---------------- Billing (hosted sites only) ----------------
from . import billing as _billing


def _owner(user: User = Depends(security.current_user)) -> User:
    if user.role != "owner":
        raise BusinessError("Only the owner can manage billing.", "forbidden", 403)
    return user


@router.get("/billing")
def billing_state(user: User = Depends(security.current_user), db: Session = Depends(get_db)):
    s = _billing.state(db)
    if user.role != "owner":
        s = {k: s[k] for k in ("enabled", "status", "days_left") if k in s}
    elif s.get("enabled"):
        s["auto"] = _billing.auto_state(db)
    db.commit()
    return s


class CheckoutIn(BaseModel):
    plan: str = Field(max_length=20)
    email: str = Field(max_length=120)
    auto: bool = False


@router.post("/billing/checkout")
def billing_checkout(body: CheckoutIn, request: Request, user: User = Depends(_owner), db: Session = Depends(get_db)):
    if not _billing.enabled():
        raise BusinessError("Billing is not used on this site.", "billing_off", 404)
    url = _billing.checkout(db, request.state.tenant, body.plan, body.email, body.auto)
    return {"url": url}


class ConfirmIn(BaseModel):
    reference: str = Field(max_length=80)


@router.post("/billing/confirm")
def billing_confirm(body: ConfirmIn, request: Request, user: User = Depends(_owner), db: Session = Depends(get_db)):
    if not _billing.enabled():
        raise BusinessError("Billing is not used on this site.", "billing_off", 404)
    r = _billing.confirm(db, body.reference, request.state.tenant)
    if r["applied"]:
        security.audit(db, user.id, "billing.paid", body.reference)
    return r


@router.post("/billing/webhook")
async def billing_webhook(request: Request):
    """Paystack calls this on the main address after a payment. We re-ask Paystack before believing it."""
    import json as _json

    from . import tenancy
    _root_only(request)
    raw = await request.body()
    if not _billing.verify_signature(raw, request.headers):
        raise BusinessError("Bad signature.", "signature", 401)
    try:
        event = _json.loads(raw)
    except ValueError:
        return {"ok": True}
    ref = ((event.get("data") or {}).get("reference")) or ""
    slug = _billing.reference_slug(ref)
    if event.get("event") != "charge.success" or not slug or not tenancy.exists(slug):
        return {"ok": True}  # not for us: acknowledge so Paystack stops resending
    with tenancy.session_factory(slug)() as tdb:
        try:
            _billing.confirm(tdb, ref, slug)
            tdb.commit()
        except BusinessError as e:
            tdb.rollback()
            if e.code == "paystack":
                raise  # Paystack was unreachable: answer with an error so it tries again later
    return {"ok": True}
