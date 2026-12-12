"""v18 on a hosted site: operator console, automatic renewal, receipts, WhatsApp across businesses."""
import hashlib
import hmac
import json
from datetime import date, timedelta

import pytest

from app import billing, clock, daily, operator, tenancy, whatsapp
from tests.conftest import N
from tests.test_billing import biz, ref
from tests.test_tenancy import BASE, hosted, signup  # noqa: F401

PW = "operator-password-2026"


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("PAYSTACK_SECRET_KEY", "sk_test_platform_key_1234")
    monkeypatch.setenv("PAYFLOW_PRICE_KOBO", "500000")
    monkeypatch.delenv("PAYSTACK_WEBHOOK_SECRET", raising=False)
    monkeypatch.setenv("PAYFLOW_OPERATOR_PASSWORD", PW)
    operator._fails.clear()
    clock.set_today(None)
    from app import routes18
    routes18._hits.clear()
    yield
    clock.set_today(None)


# ---------- operator console ----------
def op(hosted):
    c = hosted(BASE)
    assert c.post("/api/operator/login", json={"password": PW}).status_code == 200
    return c


def test_operator_is_off_without_a_strong_password(hosted, monkeypatch):
    monkeypatch.setenv("PAYFLOW_OPERATOR_PASSWORD", "short")
    assert hosted(BASE).post("/api/operator/login", json={"password": "short"}).status_code == 404


def test_operator_login_and_lockout(hosted):
    c = hosted(BASE)
    assert c.get("/api/operator/businesses").status_code == 401
    assert c.post("/api/operator/login", json={"password": "wrong-password-x"}).status_code == 401
    assert c.get("/api/operator/businesses").status_code == 401
    for _ in range(4):
        c.post("/api/operator/login", json={"password": "wrong-password-x"})
    assert c.post("/api/operator/login", json={"password": PW}).status_code == 429          # locked even for the right password
    operator._fails.clear()
    assert c.post("/api/operator/login", json={"password": PW}).status_code == 200
    assert c.get("/api/operator/businesses").status_code == 200
    c.post("/api/operator/logout")
    assert c.get("/api/operator/businesses").status_code == 401


def test_operator_is_main_address_only_and_needs_the_header(hosted):
    biz(hosted, "acme")
    tenant = hosted(f"acme.{BASE}")
    assert tenant.post("/api/operator/login", json={"password": PW}).status_code == 404
    assert tenant.get("/api/operator/businesses").status_code == 404
    from fastapi.testclient import TestClient
    from app.main import app
    bare = TestClient(app, base_url=f"http://{BASE}")                                       # no X-Requested-With
    assert bare.post("/api/operator/login", json={"password": PW}).status_code == 403


def test_operator_sees_businesses_but_never_their_money(hosted):
    c = biz(hosted, "acme")
    c.post("/api/txns", json={"kind": "in", "amount_kobo": N(777777), "account_id": 1, "note": "secret sale"})
    signup(hosted(BASE), "zed", name="Zed Foods", user="zed")
    o = op(hosted)
    d = o.get("/api/operator/businesses").json()
    assert d["count"] == 2 and {x["slug"] for x in d["items"]} == {"acme", "zed"}
    a = next(x for x in d["items"] if x["slug"] == "acme")
    assert a["name"] == "Acme Foods" and a["status"] == "trial" and a["users"] == 1 and a["entries"] >= 1 and a["signed_up"]
    assert "777777" not in json.dumps(d) and "secret sale" not in json.dumps(d)


def test_operator_can_grant_days_after_a_bank_transfer(hosted):
    c = biz(hosted, "acme")
    clock.set_today(clock.today() + timedelta(days=30))
    assert c.get("/api/billing").json()["status"] == "locked"
    o = op(hosted)
    assert o.post("/api/operator/grant", json={"slug": "acme", "days": 30}).status_code == 200
    assert c.get("/api/billing").json()["status"] == "active"
    assert o.post("/api/operator/grant", json={"slug": "nope-nope", "days": 30}).status_code == 404
    assert o.post("/api/operator/grant", json={"slug": "acme", "days": 0}).status_code == 422


# ---------- automatic renewal ----------
def paystack(monkeypatch, *, reusable=True, charge_ok=True, calls=None):
    def f(method, path, body=None):
        if calls is not None:
            calls.append((method, path, body))
        if path.startswith("/transaction/initialize"):
            return {"data": {"authorization_url": "https://checkout.paystack.com/abc"}}
        if path.startswith("/transaction/charge_authorization"):
            return {"data": {"status": "success" if charge_ok else "failed", "reference": body["reference"]}}
        r = path.rsplit("/", 1)[-1]
        amt = (calls and next((c[2]["amount"] for c in calls if c[2] and c[2].get("reference") == r), None)) or 500000
        return {"data": {"status": "success", "amount": amt, "currency": "NGN", "metadata": {"slug": "acme"}, "customer": {"email": "o@x.co"},
                         "authorization": {"reusable": reusable, "authorization_code": "AUTH_abc123", "card_type": "visa", "last4": "4081"}}}
    monkeypatch.setattr(billing, "_paystack", f)


def pay_first(c, monkeypatch, calls, auto=True):
    paystack(monkeypatch, calls=calls)
    assert c.post("/api/billing/checkout", json={"plan": "monthly", "email": "o@x.co", "auto": auto}).status_code == 200
    r = ref()
    calls.append(("x", "x", {"reference": r, "amount": 500000}))
    assert c.post("/api/billing/confirm", json={"reference": r}).json()["applied"] is True


def test_card_is_remembered_only_if_the_owner_chose_automatic(hosted, monkeypatch):
    c = biz(hosted, "acme")
    pay_first(c, monkeypatch, [], auto=True)
    a = c.get("/api/billing").json()["auto"]
    assert a == {"on": True, "card": "visa ····4081", "failed": False, "has_card": True}
    assert "AUTH_abc123" not in json.dumps(c.get("/api/billing").json())                     # the token never reaches the browser
    assert c.post("/api/billing/auto", json={"on": False}).json() == {"on": False, "card": None, "failed": False, "has_card": False}


def test_renewal_charges_once_a_day_when_due_and_extends(hosted, monkeypatch):
    c = biz(hosted, "acme")
    calls = []
    pay_first(c, monkeypatch, calls)
    paid_until = c.get("/api/billing").json()["paid_until"]
    with tenancy.session_factory("acme")() as db:
        assert billing.renew_due(db, "acme") == "not due"                                    # plenty of time left
    clock.set_today(date.fromisoformat(paid_until) - timedelta(days=1))                      # one day before it ends
    with tenancy.session_factory("acme")() as db:
        assert billing.renew_due(db, "acme") == "renewed"
        db.commit()
    charge = next(x for x in calls if x[1].startswith("/transaction/charge_authorization"))
    assert charge[2]["amount"] == 500000 and charge[2]["authorization_code"] == "AUTH_abc123" and charge[2]["metadata"]["renewal"]
    assert c.get("/api/billing").json()["paid_until"] > paid_until
    with tenancy.session_factory("acme")() as db:
        assert billing.renew_due(db, "acme") == "not due"


def test_failed_renewal_tries_daily_then_pauses_and_never_charges_when_off(hosted, monkeypatch):
    c = biz(hosted, "acme")
    calls = []
    pay_first(c, monkeypatch, calls)
    paystack(monkeypatch, charge_ok=False, calls=calls)
    clock.set_today(date.fromisoformat(c.get("/api/billing").json()["paid_until"]) - timedelta(days=1))
    got = []
    for _ in range(5):
        with tenancy.session_factory("acme")() as db:
            got.append(billing.renew_due(db, "acme"))
            db.commit()
        clock.set_today(clock.today() + timedelta(days=1))
    assert got == ["failed", "failed", "failed", "paused", "paused"]
    assert c.get("/api/billing").json()["auto"]["failed"] is True
    c.post("/api/billing/auto", json={"on": False})
    n = len([x for x in calls if "charge_authorization" in x[1]])
    with tenancy.session_factory("acme")() as db:
        assert billing.renew_due(db, "acme") == "off"
    assert len([x for x in calls if "charge_authorization" in x[1]]) == n


def test_no_card_or_trial_means_no_charge(hosted, monkeypatch):
    biz(hosted, "acme")
    paystack(monkeypatch, calls=[])
    with tenancy.session_factory("acme")() as db:
        assert billing.renew_due(db, "acme") == "off"
        billing.set_auto(db, True)
        assert billing.renew_due(db, "acme") == "off"                                        # no saved card


def test_daily_round_renews_cards(hosted, monkeypatch):
    c = biz(hosted, "acme")
    pay_first(c, monkeypatch, [])
    clock.set_today(date.fromisoformat(c.get("/api/billing").json()["paid_until"]) - timedelta(days=1))
    assert daily.run_all()["acme"] in ("ran", "already done")
    assert c.get("/api/billing").json()["status"] == "active"


# ---------- receipts and tax invoices ----------
def test_receipts_list_and_numbers(hosted, monkeypatch):
    c = biz(hosted, "acme")
    pay_first(c, monkeypatch, [])
    r = c.get("/api/billing/receipts").json()["items"]
    assert len(r) == 1 and r[0]["number"].startswith(f"PF-{clock.today().year}-") and r[0]["amount_kobo"] == 500000
    assert r[0]["title"] == "Receipt" and r[0]["vat_kobo"] == 0 and r[0]["business"] == "Acme Foods" and r[0]["months"] == 1
    assert "AUTH_" not in json.dumps(r)


def test_tax_invoice_when_the_operator_is_vat_registered(hosted, monkeypatch):
    c = biz(hosted, "acme")
    pay_first(c, monkeypatch, [])
    monkeypatch.setenv("PAYFLOW_OPERATOR_TIN", "12345678-0001")
    monkeypatch.setenv("PAYFLOW_VAT_PCT", "7.5")
    monkeypatch.setenv("PAYFLOW_OPERATOR_NAME", "Daniel Elemide Ltd")
    r = c.get("/api/billing/receipts").json()["items"][0]
    assert r["title"] == "Tax invoice" and r["vat_kobo"] == 34884 and r["net_kobo"] + r["vat_kobo"] == 500000   # 500000 × 7.5/107.5
    assert r["operator"]["name"] == "Daniel Elemide Ltd"


def test_receipts_and_auto_are_owner_only(hosted, monkeypatch):
    c = biz(hosted, "acme")
    c.post("/api/users", json={"name": "Mgr", "username": "mgr", "password": "Mgr-pass-2026-x", "role": "manager"})
    m = hosted(f"acme.{BASE}")
    m.cookies.clear()
    m.post("/api/auth/login", json={"username": "mgr", "password": "Mgr-pass-2026-x"})
    assert m.get("/api/billing/receipts").status_code == 403
    assert m.post("/api/billing/auto", json={"on": True}).status_code == 403
    assert "auto" not in m.get("/api/billing").json()


# ---------- WhatsApp with many businesses ----------
def test_whatsapp_finds_the_right_business(hosted, monkeypatch):
    for k, v in (("WHATSAPP_VERIFY_TOKEN", "v"), ("WHATSAPP_APP_SECRET", "s"), ("WHATSAPP_TOKEN", "t"), ("WHATSAPP_PHONE_ID", "1")):
        monkeypatch.setenv(k, v)
    replies = []
    monkeypatch.setattr(whatsapp, "send", lambda to, t: replies.append((to, t)))
    whatsapp._cache.clear()
    a = biz(hosted, "acme")
    signup(hosted(BASE), "zed", name="Zed Foods", user="zed")
    z = hosted(f"zed.{BASE}")
    assert z.post("/api/auth/login", json={"username": "zed", "password": "Ada-pass-2026-x"}).status_code == 200
    assert a.put("/api/whatsapp/link", json={"phone": "08031112222"}).status_code == 200
    assert z.put("/api/whatsapp/link", json={"phone": "08031112222"}).status_code == 409      # one number, one business
    assert z.put("/api/whatsapp/link", json={"phone": "08033334444"}).status_code == 200
    root = hosted(BASE)

    def post(sender, text, mid):
        raw = json.dumps({"entry": [{"changes": [{"value": {"messages": [{"id": mid, "from": sender, "type": "text", "text": {"body": text}}]}}]}]}).encode()
        return root.post("/api/whatsapp/webhook", content=raw, headers={"x-hub-signature-256": "sha256=" + hmac.new(b"s", raw, hashlib.sha256).hexdigest()})
    assert post("2348033334444", "Sold rice 80k", "q1").status_code == 200
    assert post("2348033334444", "yes", "q2").status_code == 200
    assert z.get("/api/reports/home").json()["cash_kobo"] == 100_000 + N(80000)            # saved in Zed's books
    assert a.get("/api/reports/home").json()["cash_kobo"] == 100_000                       # not Acme's
