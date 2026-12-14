"""Staff, salary advances and the monthly payroll run.

Money is recorded the way PayFlow records everything else: when it moves. An advance is a cash-out under "Salaries and wages" the day it is given.
At payroll the advance is taken back from the salary, so only the NET is paid out that day. Over time the total cost is exactly the salary.
Only the owner can see or change any of this. Nothing here ever pays anyone by itself: it records what the owner paid.
"""
from __future__ import annotations

import re
from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock, ledger
from .errors import BusinessError
from .models import Category, PayrollPayment, Setting, Staff, StaffAdvance, Txn
from .security import audit

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
CAT = "Salaries and wages"


def _cat(db: Session) -> int:
    c = ledger.category_by_name(db, CAT)
    if c and c.kind == "expense":
        return c.id
    c = Category(name=CAT, kind="expense", icon="👥")
    db.add(c)
    db.flush()
    return c.id


def month_label(m: str) -> str:
    return f"{MONTHS[int(m[5:]) - 1]} {m[:4]}"


def _month(m: str) -> str:
    if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", m or ""):
        raise BusinessError("Choose a month.")
    t = clock.today()
    if m > f"{t.year}-{t.month:02d}":
        raise BusinessError("You cannot pay a salary for a future month.")
    if int(m[:4]) < t.year - 5:
        raise BusinessError("That month is too far back.")
    return m


def get(db: Session, sid: int) -> Staff:
    s = db.get(Staff, sid)
    if not s or not s.active:
        raise BusinessError("That person was not found.", status=404)
    return s


def outstanding(db: Session, sid: int) -> int:
    given = db.scalar(select(func.coalesce(func.sum(StaffAdvance.amount_kobo), 0)).where(StaffAdvance.staff_id == sid, StaffAdvance.voided_at.is_(None))) or 0
    taken = db.scalar(select(func.coalesce(func.sum(PayrollPayment.deducted_kobo), 0)).where(PayrollPayment.staff_id == sid, PayrollPayment.voided_at.is_(None))) or 0
    return given - taken


def _paid(db: Session, sid: int, month: str) -> PayrollPayment | None:
    return db.scalar(select(PayrollPayment).where(PayrollPayment.staff_id == sid, PayrollPayment.month == month, PayrollPayment.voided_at.is_(None)))


def listing(db: Session) -> dict:
    items = []
    for s in db.scalars(select(Staff).where(Staff.active.is_(True)).order_by(Staff.name)):
        last = db.scalar(select(func.max(PayrollPayment.month)).where(PayrollPayment.staff_id == s.id, PayrollPayment.voided_at.is_(None)))
        items.append({"id": s.id, "name": s.name, "phone": s.phone, "title": s.title, "salary_kobo": s.salary_kobo, "advance_kobo": outstanding(db, s.id), "last_paid": last or ""})
    return {"items": items, "monthly_total_kobo": sum(i["salary_kobo"] for i in items), "advances_kobo": sum(i["advance_kobo"] for i in items)}


def save(db: Session, user, sid: int | None, *, name: str, phone: str = "", title: str = "", salary_kobo: int = 0) -> Staff:
    name = " ".join((name or "").split())[:80]
    if len(name) < 2:
        raise BusinessError("Enter the person's name.")
    if salary_kobo < 0 or salary_kobo > ledger.MAX_KOBO:
        raise BusinessError("Check the monthly salary.")
    if db.scalar(select(func.count(Staff.id)).where(func.lower(Staff.name) == name.lower(), Staff.active.is_(True), Staff.id != (sid or 0))):
        raise BusinessError("You already have someone with that name.")
    s = get(db, sid) if sid else Staff()
    s.name, s.phone, s.title, s.salary_kobo = name, re.sub(r"[^\d+()\- ]", "", phone or "")[:30], " ".join((title or "").split())[:60], salary_kobo
    if not sid:
        db.add(s)
    db.flush()
    audit(db, user.id, "staff.edit" if sid else "staff.add", s.name)
    return s


def retire(db: Session, user, sid: int) -> None:
    s = get(db, sid)
    if outstanding(db, sid) > 0:
        raise BusinessError("This person still owes an advance. Take it back in a salary, or undo it, before removing them.")
    s.active = False
    audit(db, user.id, "staff.remove", s.name)


def give_advance(db: Session, user, sid: int, *, amount_kobo: int, account_id: int, date_: date | None = None, note: str = "") -> StaffAdvance:
    s = get(db, sid)
    amt = ledger.kobo(amount_kobo)
    t = ledger.add_txn(db, user, kind="out", amount_kobo=amt, account_id=account_id, date_=date_, category_id=_cat(db), note=f"Salary advance: {s.name}"[:200])
    a = StaffAdvance(staff_id=sid, date=t.date, amount_kobo=amt, txn_id=t.id, note=(note or "").strip()[:120])
    db.add(a)
    db.flush()
    audit(db, user.id, "staff.advance", f"{s.name} {amt}")
    return a


def void_advance(db: Session, user, aid: int) -> None:
    a = db.get(StaffAdvance, aid)
    if not a or a.voided_at:
        raise BusinessError("That advance was not found.", status=404)
    if outstanding(db, a.staff_id) - a.amount_kobo < 0:
        raise BusinessError("Part of this advance was already taken back from a salary. Undo that salary payment first.")
    a.voided_at = clock.utcnow()
    if a.txn_id:
        ledger.void_txn(db, user, a.txn_id)
    audit(db, user.id, "staff.advance.void", str(a.id))


def preview(db: Session, month: str) -> dict:
    month = _month(month)
    rows = []
    for s in db.scalars(select(Staff).where(Staff.active.is_(True)).order_by(Staff.name)):
        paid = _paid(db, s.id, month)
        adv = outstanding(db, s.id)
        ded = min(adv, s.salary_kobo)
        rows.append({"staff_id": s.id, "name": s.name, "title": s.title, "salary_kobo": s.salary_kobo, "advance_kobo": adv, "deduct_kobo": ded, "net_kobo": s.salary_kobo - ded,
                     "paid": bool(paid), "payment_id": paid.id if paid else None, "no_salary": s.salary_kobo <= 0})
    due = [r for r in rows if not r["paid"] and not r["no_salary"]]
    return {"month": month, "label": month_label(month), "rows": rows, "net_total_kobo": sum(r["net_kobo"] for r in due), "gross_total_kobo": sum(r["salary_kobo"] for r in due), "due_count": len(due)}


def run(db: Session, user, month: str, *, account_id: int, date_: date | None, lines: list[dict]) -> dict:
    month = _month(month)
    if not lines:
        raise BusinessError("Choose who to pay.")
    cat = _cat(db)
    paid_n = net_total = 0
    seen: set[int] = set()
    for ln in lines:
        sid, ded = int(ln["staff_id"]), int(ln.get("deduct_kobo") or 0)
        if sid in seen:
            raise BusinessError("The same person appears twice.")
        seen.add(sid)
        s = get(db, sid)
        if s.salary_kobo <= 0:
            raise BusinessError(f"{s.name} has no monthly salary set.")
        if _paid(db, sid, month):
            raise BusinessError(f"{s.name} was already paid for {month_label(month)}.")
        adv = outstanding(db, sid)
        if ded < 0 or ded > adv or ded > s.salary_kobo:
            raise BusinessError(f"For {s.name}, the amount taken back must be between ₦0 and ₦{min(adv, s.salary_kobo) // 100:,}.")
        net = s.salary_kobo - ded
        txn = None
        if net > 0:
            txn = ledger.add_txn(db, user, kind="out", amount_kobo=net, account_id=account_id, date_=date_, category_id=cat, note=f"Salary {month_label(month)}: {s.name}"[:200])
        db.add(PayrollPayment(staff_id=sid, month=month, date=(txn.date if txn else (date_ or clock.today())), gross_kobo=s.salary_kobo, deducted_kobo=ded, net_kobo=net, txn_id=txn.id if txn else None))
        paid_n += 1
        net_total += net
    db.flush()
    audit(db, user.id, "payroll.run", f"{month} {paid_n} people {net_total}")
    return {"month": month, "paid": paid_n, "net_total_kobo": net_total}


def undo_payment(db: Session, user, pid: int) -> None:
    p = db.get(PayrollPayment, pid)
    if not p or p.voided_at:
        raise BusinessError("That payment was not found.", status=404)
    later = db.scalar(select(func.count(PayrollPayment.id)).where(PayrollPayment.staff_id == p.staff_id, PayrollPayment.voided_at.is_(None), PayrollPayment.month > p.month))
    if later:
        raise BusinessError("A later month was paid after this one. Undo the later month first.")
    p.voided_at = clock.utcnow()
    if p.txn_id:
        ledger.void_txn(db, user, p.txn_id)
    audit(db, user.id, "payroll.undo", f"{p.month} #{p.id}")


def payslip(db: Session, pid: int) -> dict:
    p = db.get(PayrollPayment, pid)
    if not p or p.voided_at:
        raise BusinessError("That payment was not found.", status=404)
    s = db.get(Staff, p.staff_id)
    biz = db.get(Setting, "business")
    return {"business": biz.value if biz else "", "name": s.name, "title": s.title, "phone": s.phone, "month": p.month, "label": month_label(p.month), "date": p.date.isoformat(),
            "gross_kobo": p.gross_kobo, "deducted_kobo": p.deducted_kobo, "net_kobo": p.net_kobo, "advance_left_kobo": outstanding(db, p.staff_id)}


def payslip_text(sl: dict) -> str:
    n = lambda k: "₦" + f"{k / 100:,.2f}".replace(".00", "")
    first = (sl["name"].split() or ["there"])[0]
    lines = [f"Hello {first}, your pay slip for {sl['label']}" + (f" from {sl['business']}" if sl["business"] else "") + ":", f"Salary: {n(sl['gross_kobo'])}"]
    if sl["deducted_kobo"]:
        lines.append(f"Advance taken back: {n(sl['deducted_kobo'])}")
    lines.append(f"Paid to you: {n(sl['net_kobo'])}")
    if sl["advance_left_kobo"]:
        lines.append(f"Advance still to be taken back: {n(sl['advance_left_kobo'])}")
    return "\n".join(lines)


def history(db: Session, sid: int) -> dict:
    s = db.get(Staff, sid)
    if not s:
        raise BusinessError("That person was not found.", status=404)
    pays = [{"id": p.id, "month": p.month, "label": month_label(p.month), "date": p.date.isoformat(), "gross_kobo": p.gross_kobo, "deducted_kobo": p.deducted_kobo, "net_kobo": p.net_kobo}
            for p in db.scalars(select(PayrollPayment).where(PayrollPayment.staff_id == sid, PayrollPayment.voided_at.is_(None)).order_by(PayrollPayment.month.desc()))]
    advs = [{"id": a.id, "date": a.date.isoformat(), "amount_kobo": a.amount_kobo, "note": a.note} for a in db.scalars(select(StaffAdvance).where(StaffAdvance.staff_id == sid, StaffAdvance.voided_at.is_(None)).order_by(StaffAdvance.date.desc(), StaffAdvance.id.desc()))]
    return {"staff": {"id": s.id, "name": s.name, "title": s.title, "phone": s.phone, "salary_kobo": s.salary_kobo}, "advance_kobo": outstanding(db, sid), "payments": pays, "advances": advs}
