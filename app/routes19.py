"""v19 endpoints: spreadsheet import, customer statements, barcode lookup, branches, payroll, receipt photos."""
from __future__ import annotations

import datetime as dt

from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from . import acctstmt, clock, importer, mailer, security, stock
from .api import setting
from .db import get_db
from .errors import BusinessError
from .models import Party, Product, User
from .security import need, need_any

router = APIRouter(prefix="/api")


# ---------------- spreadsheet import ----------------
class SheetIn(BaseModel):
    kind: str = Field(max_length=12)
    filename: str = Field("", max_length=120)
    content_b64: str = Field("", max_length=4_400_000)
    text: str = Field("", max_length=3_200_000)
    mapping: dict[str, str | None] | None = None
    as_of: dt.date | None = None


@router.get("/import/template/{kind}.csv")
def import_template(kind: str, user: User = Depends(need("write"))):
    return PlainTextResponse(importer.template_csv(kind), media_type="text/csv", headers={"content-disposition": f"attachment; filename=payflow-{kind}-template.csv"})


@router.post("/import/sheet/preview")
def import_preview(body: SheetIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    rows = importer.read_table(filename=body.filename, content_b64=body.content_b64, text=body.text)
    return importer.analyse(db, body.kind, rows, body.mapping)


@router.post("/import/sheet/commit")
def import_commit(body: SheetIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    rows = importer.read_table(filename=body.filename, content_b64=body.content_b64, text=body.text)
    return importer.commit(db, user, body.kind, rows, body.mapping, body.as_of)


# ---------------- customer / supplier statements ----------------
@router.get("/parties/{pid}/statement")
def party_statement(pid: int, start: dt.date | None = None, end: dt.date | None = None, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    s = acctstmt.build(db, pid, start, end)
    s["text"] = acctstmt.as_text(s)
    return s


class StmtEmailIn(BaseModel):
    to: str = Field(max_length=120)
    start: dt.date | None = None
    end: dt.date | None = None


@router.post("/parties/{pid}/statement/email")
def party_statement_email(pid: int, body: StmtEmailIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    s = acctstmt.build(db, pid, body.start, body.end)
    biz = setting(db, "business")
    mailer.send(db, body.to, f"Statement from {biz}" if biz else "Your statement", acctstmt.as_text(s), html=acctstmt.as_html(s), from_name=biz or "PayFlow")
    security.audit(db, user.id, "email.statement", s["party"]["name"])
    return {"sent": True}


# ---------------- barcode ----------------
@router.get("/stock/barcode/{code}")
def barcode_lookup(code: str, user: User = Depends(need_any("read", "till")), db: Session = Depends(get_db)):
    import re
    code = re.sub(r"[^0-9A-Za-z\-]", "", code)[:40]
    if not code:
        raise BusinessError("That barcode could not be read.")
    p = db.scalar(select(Product).where(Product.barcode == code, Product.active.is_(True)))
    if not p:
        raise BusinessError("No product has that barcode yet.", "no_barcode", 404)
    item = next((i for i in stock.listing(db)["items"] if i["id"] == p.id), None)
    if "read" not in security.CAPS[user.role]:
        item = {k: item[k] for k in ("id", "name", "unit", "price_kobo", "qty", "status", "barcode")}
    return item


# ---------------- receipt photo ----------------
class ScanIn(BaseModel):
    image_b64: str = Field(max_length=5_200_000)
    mime: str = Field(max_length=20)


@router.post("/receipts/scan")
def receipt_scan(body: ScanIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    from . import receipts
    security.audit(db, user.id, "receipt.scan", "")          # the photo itself is never stored
    return receipts.scan(db, body.image_b64, body.mime)


# ---------------- branches ----------------
def _owner(request: Request, user: User = Depends(security.current_user), db: Session = Depends(get_db)) -> User:
    if user.role != "owner":
        raise BusinessError("Only the owner can do this.", "forbidden", 403)
    security._check_paid(request, db)      # a lapsed subscription pauses these writes too (advances and payroll record cash-outs)
    return user


class BranchIn(BaseModel):
    name: str = Field(max_length=60)


class AssignIn(BaseModel):
    branch_id: int | None = None


@router.get("/branches")
def branches_list(user: User = Depends(need_any("read", "till")), db: Session = Depends(get_db)):
    from . import branches
    return {"items": branches.listing(db), "mine": user.branch_id}


@router.post("/branches")
def branches_add(body: BranchIn, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import branches
    return {"id": branches.save(db, user, None, body.name).id}


@router.put("/branches/{bid}")
def branches_edit(bid: int, body: BranchIn, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import branches
    branches.save(db, user, bid, body.name)
    return {"ok": True}


@router.delete("/branches/{bid}")
def branches_close(bid: int, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import branches
    branches.retire(db, user, bid)
    return {"ok": True}


@router.put("/users/{uid}/branch")
def user_branch(uid: int, body: AssignIn, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import branches
    branches.assign(db, user, uid, body.branch_id)
    return {"ok": True}


@router.get("/reports/branches")
def branches_report(month: str | None = None, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    from . import branches, reports
    s, e = reports.month_range(month)
    out = branches.compare(db, s, e)
    out["month"] = f"{s.year}-{s.month:02d}"
    out["label"] = f"{reports.MONTHS[s.month - 1]} {s.year}"
    return out


# ---------------- staff and payroll (owner only) ----------------
class StaffIn(BaseModel):
    name: str = Field(max_length=80)
    phone: str = Field("", max_length=30)
    title: str = Field("", max_length=60)
    salary_kobo: int = Field(0, ge=0)


class AdvanceIn(BaseModel):
    amount_kobo: int
    account_id: int
    date: dt.date | None = None
    note: str = Field("", max_length=120)


class PayLine(BaseModel):
    staff_id: int
    deduct_kobo: int = Field(0, ge=0)


class PayRunIn(BaseModel):
    month: str = Field(max_length=7)
    account_id: int
    date: dt.date | None = None
    lines: list[PayLine] = Field(max_length=200)


@router.get("/staff")
def staff_list(user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import payroll
    return payroll.listing(db)


@router.post("/staff")
def staff_add(body: StaffIn, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import payroll
    return {"id": payroll.save(db, user, None, **body.model_dump()).id}


@router.put("/staff/{sid}")
def staff_edit(sid: int, body: StaffIn, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import payroll
    payroll.save(db, user, sid, **body.model_dump())
    return {"ok": True}


@router.delete("/staff/{sid}")
def staff_remove(sid: int, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import payroll
    payroll.retire(db, user, sid)
    return {"ok": True}


@router.get("/staff/{sid}/history")
def staff_history(sid: int, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import payroll
    return payroll.history(db, sid)


@router.post("/staff/{sid}/advance")
def staff_advance(sid: int, body: AdvanceIn, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import payroll
    return {"id": payroll.give_advance(db, user, sid, amount_kobo=body.amount_kobo, account_id=body.account_id, date_=body.date, note=body.note).id}


@router.delete("/staff/advances/{aid}")
def staff_advance_void(aid: int, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import payroll
    payroll.void_advance(db, user, aid)
    return {"ok": True}


@router.get("/payroll/preview")
def payroll_preview(month: str, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import payroll
    return payroll.preview(db, month)


@router.post("/payroll/run")
def payroll_run(body: PayRunIn, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import payroll
    return payroll.run(db, user, body.month, account_id=body.account_id, date_=body.date, lines=[l.model_dump() for l in body.lines])


@router.delete("/payroll/payments/{pid}")
def payroll_undo(pid: int, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import payroll
    payroll.undo_payment(db, user, pid)
    return {"ok": True}


@router.get("/payroll/payments/{pid}/payslip")
def payroll_payslip(pid: int, user: User = Depends(_owner), db: Session = Depends(get_db)):
    from . import payroll
    sl = payroll.payslip(db, pid)
    sl["text"] = payroll.payslip_text(sl)
    return sl
