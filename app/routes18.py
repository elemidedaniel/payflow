"""v18 endpoints: weekly report card, email, customer pay links, connections (WhatsApp, bank feed), operator console, billing extras."""
from __future__ import annotations

import json
import os
import time
from collections import defaultdict

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import billing, clock, feeds, ledger, mailer, operator, paylinks, security, statements, tenancy, weekly, whatsapp
from .api import setting
from .db import get_db
from .errors import BusinessError
from .models import Invoice, User
from .security import need, need_any

router = APIRouter(prefix="/api")


def _owner(user: User = Depends(security.current_user)) -> User:
    if user.role != "owner":
        raise BusinessError("Only the owner can do this.", "forbidden", 403)
    return user


def _origin(request: Request) -> str:
    base = os.getenv("PAYFLOW_PUBLIC_URL", "").rstrip("/")
    if base and not tenancy.multi():
        return base
    proto = request.headers.get("x-forwarded-proto", request.url.scheme).split(",")[0].strip()
    host = (request.headers.get("x-forwarded-host") or request.headers.get("host") or "").split(",")[0].strip()
    return f"{proto if proto in ('http', 'https') else 'https'}://{host}"


_hits: dict[str, list[float]] = defaultdict(list)


def _slow(request: Request, bucket: str, n: int = 30, per: int = 60) -> None:
    """Public pages are open to anyone, so each address gets a limited number of tries a minute."""
    ip = (request.headers.get("x-forwarded-for", "") or (request.client.host if request.client else "")).split(",")[0].strip()
    k, now = f"{bucket}:{ip}", time.time()
    _hits[k] = [t for t in _hits[k] if now - t < per]
    if len(_hits[k]) >= n:
        raise BusinessError("Too many tries. Please wait a minute.", "slow_down", 429)
    _hits[k].append(now)


# ---------------- weekly report card + email ----------------
@router.get("/reports/weekly")
def weekly_card(end: str | None = None, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    import datetime as dt
    try:
        e = dt.date.fromisoformat(end) if end else None
    except ValueError as ex:
        raise BusinessError("That date is not valid.") from ex
    c = weekly.card(db, e)
    return {**c, "business": setting(db, "business"), "text": weekly.as_text(c, setting(db, "business")), "email_on": mailer.configured()}


class EmailIn(BaseModel):
    to: str = Field(max_length=120)


@router.post("/reports/weekly/email")
def weekly_email(body: EmailIn, user: User = Depends(need("read")), db: Session = Depends(get_db)):
    c, biz = weekly.card(db), setting(db, "business")
    mailer.send(db, body.to, f"{biz}: weekly report card", weekly.as_text(c, biz), html=weekly.as_html(c, biz), from_name=biz or "PayFlow")
    security.audit(db, user.id, "email.weekly", "")
    return {"sent": True}


# ---------------- invoices: pay link + email ----------------
@router.post("/invoices/{iid}/paylink")
def invoice_paylink(iid: int, request: Request, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    token = paylinks.link_for(db, iid)
    return {"url": f"{_origin(request)}/pay/{token}"}


@router.post("/invoices/{iid}/email")
def invoice_email(iid: int, body: EmailIn, request: Request, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    inv = db.get(Invoice, iid)
    if not inv or inv.voided_at or inv.kind != "receivable":
        raise BusinessError("That invoice cannot be emailed.")
    v = ledger.invoice_view(inv, ledger.paid_map(db, [inv.id]).get(inv.id, 0), clock.today())
    biz, first = setting(db, "business"), (inv.party.name.split() or ["there"])[0]
    n = lambda k: f"₦{k / 100:,.2f}".replace(".00", "")
    lines = [f"Hello {first},", "", f"Here is invoice {inv.number} from {biz}.", f"Total: {n(inv.total_kobo)}"]
    if v["open_kobo"] > 0:
        lines += [f"Balance due: {n(v['open_kobo'])}", f"Please pay by {v['due_date']}."]
        if paylinks.key(db):
            lines += ["", f"Pay online: {_origin(request)}/pay/{paylinks.link_for(db, inv.id)}"]
    else:
        lines += ["This invoice is paid in full. Thank you!"]
    lines += ["", f"Thank you for your business, {biz}"]
    mailer.send(db, body.to, f"Invoice {inv.number} from {biz}", "\n".join(lines), from_name=biz or "PayFlow")
    security.audit(db, user.id, "email.invoice", inv.number)
    return {"sent": True}


# ---------------- customers pay online (public) ----------------
class PaySettingsIn(BaseModel):
    secret_key: str | None = Field(None, max_length=120)
    account_id: int | None = None


@router.put("/pay/settings")
def pay_settings(body: PaySettingsIn, user: User = Depends(_owner), db: Session = Depends(get_db)):
    paylinks.save_settings(db, body.secret_key, body.account_id)
    security.audit(db, user.id, "pay.settings", "key changed" if body.secret_key is not None else "account changed")
    return paylinks.settings_out(db)


@router.get("/pay/p/{token}")
def pay_view(token: str, request: Request, db: Session = Depends(get_db)):
    _slow(request, "pay-view")
    return paylinks.public_view(db, token, setting(db, "business"))


class PayStartIn(BaseModel):
    email: str = Field(max_length=120)
    amount_kobo: int | None = Field(None, ge=1, le=100_000_000_000)


@router.post("/pay/p/{token}/start")
def pay_start(token: str, body: PayStartIn, request: Request, db: Session = Depends(get_db)):
    _slow(request, "pay-start", 10)
    return {"url": paylinks.start(db, token, body.email, body.amount_kobo, f"{_origin(request)}/pay/{token}")}


class PayCheckIn(BaseModel):
    reference: str = Field(max_length=80)


@router.post("/pay/p/{token}/check")
def pay_check(token: str, body: PayCheckIn, request: Request, db: Session = Depends(get_db)):
    _slow(request, "pay-check", 20)
    row, inv = paylinks._by_token(db, token)
    if not body.reference.startswith(f"pi-{inv.id}-"):
        raise BusinessError("That payment is not for this invoice.", "mismatch", 400)
    r = paylinks.confirm(db, body.reference)
    return {"applied": r.get("applied", False)}


@router.post("/pay/webhook")
async def pay_webhook(request: Request, db: Session = Depends(get_db)):
    """The business's own Paystack calls this (set it to https://<business address>/api/pay/webhook)."""
    raw = await request.body()
    if not paylinks.verify_webhook(db, raw, request.headers.get("x-paystack-signature", "")):
        raise BusinessError("Bad signature.", "signature", 401)
    try:
        ev = json.loads(raw)
    except ValueError:
        return {"ok": True}
    ref = ((ev.get("data") or {}).get("reference")) or ""
    if ev.get("event") == "charge.success" and paylinks.REF.match(ref):
        try:
            paylinks.confirm(db, ref)
        except BusinessError as e:
            if e.code == "paystack":
                raise
    return {"ok": True}


# ---------------- connections: email, online payments, WhatsApp, bank feed ----------------
@router.get("/connections")
def connections(user: User = Depends(need_any("read", "write", "till")), db: Session = Depends(get_db)):
    caps = security.CAPS[user.role]
    return {"email": {"configured": mailer.configured()},
            "pay": paylinks.settings_out(db) if user.role == "owner" else None,
            "whatsapp": whatsapp.status(db, user) if ("write" in caps or "till" in caps) else None,
            "feeds": feeds.settings_out(db) if "write" in caps else None,
            "is_owner": user.role == "owner"}


class PhoneIn(BaseModel):
    phone: str = Field(max_length=30)


@router.put("/whatsapp/link")
def wa_link(body: PhoneIn, user: User = Depends(need_any("write", "till")), db: Session = Depends(get_db)):
    if not whatsapp.enabled():
        raise BusinessError("WhatsApp capture is not set up on this PayFlow yet. Ask whoever runs it to add the WhatsApp settings.", "wa_off", 503)
    whatsapp.link(db, user, body.phone)
    security.audit(db, user.id, "whatsapp.link", "")
    return whatsapp.status(db, user)


@router.delete("/whatsapp/link")
def wa_unlink(user: User = Depends(need_any("write", "till")), db: Session = Depends(get_db)):
    whatsapp.unlink(db, user)
    return whatsapp.status(db, user)


@router.get("/whatsapp/webhook")
def wa_verify(request: Request):
    q = request.query_params
    return Response(whatsapp.verify_challenge(q.get("hub.mode", ""), q.get("hub.verify_token", ""), q.get("hub.challenge", "")), media_type="text/plain")


@router.post("/whatsapp/webhook")
async def wa_receive(request: Request):
    """Meta calls this for every message. Each is checked, turned into a draft, and answered; nothing is saved until the sender says YES."""
    raw = await request.body()
    if not whatsapp.enabled() or not whatsapp.verify_signature(raw, request.headers.get("x-hub-signature-256", "")):
        raise BusinessError("Bad signature.", "signature", 401)
    try:
        msgs = whatsapp.messages(json.loads(raw))
    except ValueError:
        return {"ok": True}
    for m in msgs[:20]:
        try:
            slug = whatsapp.find_business(m["from"])
            if slug is None:
                continue
            with tenancy.session_factory(slug or None)() as db:
                db.info["tenant"] = slug or ""
                reply = whatsapp.handle(db, m)
                db.commit()
            if reply:
                whatsapp.send(m["from"], reply)
        except Exception:
            whatsapp.log.exception("WhatsApp message failed")
    return {"ok": True}


class FeedSettingsIn(BaseModel):
    public_key: str | None = Field(None, max_length=140)
    secret_key: str | None = Field(None, max_length=180)


@router.put("/feeds/settings")
def feeds_settings(body: FeedSettingsIn, user: User = Depends(_owner), db: Session = Depends(get_db)):
    feeds.save_settings(db, body.public_key, body.secret_key)
    security.audit(db, user.id, "feeds.settings", "")
    return feeds.settings_out(db)


class FeedLinkIn(BaseModel):
    code: str = Field(max_length=220)
    account_id: int


@router.post("/feeds/link")
def feeds_link(body: FeedLinkIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    r = feeds.link(db, body.code, body.account_id)
    security.audit(db, user.id, "feeds.link", f"account {body.account_id}")
    return {**r, **feeds.settings_out(db)}


@router.delete("/feeds/link/{account_id}")
def feeds_unlink(account_id: int, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    feeds.unlink(db, account_id)
    return feeds.settings_out(db)


class FeedPullIn(BaseModel):
    account_id: int
    days: int = Field(30, ge=1, le=90)


@router.post("/feeds/pull")
def feeds_pull(body: FeedPullIn, user: User = Depends(need("write")), db: Session = Depends(get_db)):
    ledger._check_account(db, body.account_id)
    text = feeds.pull_csv(db, body.account_id, body.days)
    return statements.preview(db, text, body.account_id)  # same review screen as an uploaded statement


# ---------------- billing extras ----------------
class AutoIn(BaseModel):
    on: bool


@router.post("/billing/auto")
def billing_auto(body: AutoIn, user: User = Depends(_owner), db: Session = Depends(get_db)):
    if not billing.enabled():
        raise BusinessError("Billing is not used on this site.", "billing_off", 404)
    r = billing.set_auto(db, body.on)
    security.audit(db, user.id, "billing.auto", "on" if body.on else "off")
    return r


@router.get("/billing/receipts")
def billing_receipts(user: User = Depends(_owner), db: Session = Depends(get_db)):
    return {"items": billing.receipts(db, setting(db, "business"))}


# ---------------- operator console (hosted, main address only) ----------------
def _op(request: Request) -> None:
    if not tenancy.multi() or not getattr(request.state, "root", False):
        raise BusinessError("Not found.", "not_found", 404)
    operator.check(request.cookies.get("pf_op"))


class OpLoginIn(BaseModel):
    password: str = Field(max_length=200)


@router.post("/operator/login")
def op_login(body: OpLoginIn, request: Request, response: Response):
    if not tenancy.multi() or not getattr(request.state, "root", False):
        raise BusinessError("Not found.", "not_found", 404)
    if request.headers.get("x-requested-with") != "payflow":
        raise BusinessError("Please use the PayFlow page.", "csrf", 403)
    ip = (request.headers.get("x-forwarded-for", "") or (request.client.host if request.client else "")).split(",")[0].strip()
    tok = operator.login(body.password, ip)
    response.set_cookie("pf_op", tok, httponly=True, samesite="strict", secure=os.getenv("PAYFLOW_SECURE_COOKIES") == "1", max_age=operator.TTL, path="/")
    return {"ok": True}


@router.post("/operator/logout")
def op_logout(response: Response):
    response.delete_cookie("pf_op", path="/")
    return {"ok": True}


@router.get("/operator/businesses")
def op_businesses(request: Request):
    _op(request)
    return operator.businesses()


@router.get("/operator/health")
def op_health(request: Request):
    """System health: database, daily round, backups, disk. Never any business's figures."""
    _op(request)
    from . import ops
    rows = ops.check()
    return {"overall": ops.worst(rows), "checks": rows}


class OpGrantIn(BaseModel):
    slug: str = Field(max_length=60)
    days: int = Field(ge=1, le=3660)


@router.post("/operator/grant")
def op_grant(body: OpGrantIn, request: Request):
    _op(request)
    if request.headers.get("x-requested-with") != "payflow":
        raise BusinessError("Please use the PayFlow page.", "csrf", 403)
    with tenancy.session_factory(tenancy.check_slug(body.slug))() as tdb:
        end = billing.grant_days(tdb, body.days)
        tdb.commit()
    return {"paid_until": end.isoformat()}
