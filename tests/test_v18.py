"""v18: till stock selling, weekly card, email, customer pay links, WhatsApp capture, bank feed. No outside service is ever called."""
import hashlib
import hmac
import json
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app import clock, feeds, mailer, paylinks, whatsapp
from app.main import app
from tests.conftest import N
from tests.test_books import acct, cat, party
from tests.test_stock import product, row


@pytest.fixture(autouse=True)
def _fresh_limits():
    from app import routes18
    routes18._hits.clear()
    yield
    routes18._hits.clear()


def cashier(owner, username="chi"):
    owner.post("/api/users", json={"name": "Chi", "username": username, "password": "till2026", "role": "cashier"})
    c = TestClient(app)
    c.headers["x-requested-with"] = "payflow"
    assert c.post("/api/auth/login", json={"username": username, "password": "till2026"}).status_code == 200
    return c


def make_invoice(c, who="Bola Stores", amount=10000, due_days=5):
    pid = party(c, who)
    t = clock.today()
    due = t + timedelta(days=due_days)
    r = c.post("/api/invoices", json={"kind": "receivable", "party_id": pid, "total_kobo": N(amount), "issue_date": min(t, due).isoformat(), "due_date": due.isoformat(), "category_id": cat(c, "Sales")})
    assert r.status_code == 200, r.text
    return r.json()["id"], pid


# ---------- till: sell from stock ----------
def test_cashier_sells_from_stock_without_seeing_costs(owner):
    a = acct(owner, "cash")
    p = product(owner)
    c = cashier(owner)
    item = c.get("/api/products").json()["items"][0]
    assert "cost_kobo" not in item and "profit_30d_kobo" not in item and item["price_kobo"] == N(50000)
    r = c.post(f"/api/products/{p}/sell", json={"qty": 2, "account_id": a})
    assert r.status_code == 200 and r.json()["total_kobo"] == N(100000)
    assert c.get("/api/till").json()["total_kobo"] == N(100000)                       # shows in the cashier's day
    assert c.post(f"/api/products/{p}/sell", json={"qty": 1, "account_id": a, "price_kobo": 1}).status_code == 403   # no custom price
    assert row(owner, p)["qty"] == 8


# ---------- weekly report card ----------
def test_weekly_card_adds_up_and_compares_with_last_week(owner):
    a = acct(owner, "bank")
    t = clock.today()
    for days_ago, kind, amt, c_ in ((1, "in", 5000, "Sales"), (2, "in", 3000, "Sales"), (3, "out", 2000, "Rent"), (9, "in", 1000, "Sales")):
        owner.post("/api/txns", json={"kind": kind, "amount_kobo": N(amt), "account_id": a, "category_id": cat(owner, c_), "date": (t - timedelta(days=days_ago)).isoformat()})
    c = owner.get("/api/reports/weekly").json()
    assert (c["income_kobo"], c["cost_kobo"], c["profit_kobo"]) == (N(8000), N(2000), N(6000))
    assert c["prev_income_kobo"] == N(1000) and c["profit_change"]["dir"] == "up"
    assert "profit of ₦6,000" in c["headline"] and c["top_costs"][0]["name"] == "Rent"
    assert "Profit:      ₦6,000" in c["text"]
    assert owner.get("/api/reports/weekly?end=nope").status_code == 400


def test_weekly_card_empty_week_and_late_customers(owner):
    assert owner.get("/api/reports/weekly").json()["headline"] == "Nothing was recorded this week."
    iid, pid = make_invoice(owner, due_days=-10)
    c = owner.get("/api/reports/weekly").json()
    assert c["late"] and c["late"][0]["name"] == "Bola Stores" and any("late customer" in x for x in c["todo"])


def test_weekly_card_is_closed_to_cashiers(owner):
    assert cashier(owner).get("/api/reports/weekly").status_code == 403


# ---------- email ----------
@pytest.fixture()
def smtp(monkeypatch):
    sent = []
    monkeypatch.setenv("PAYFLOW_SMTP_HOST", "smtp.test")
    monkeypatch.setenv("PAYFLOW_SMTP_FROM", "no-reply@payflow.test")
    monkeypatch.setattr(mailer, "_deliver", lambda msg: sent.append(msg))
    return sent


def test_email_the_weekly_card(owner, smtp):
    r = owner.post("/api/reports/weekly/email", json={"to": "partner@example.com"})
    assert r.status_code == 200 and len(smtp) == 1
    m = smtp[0]
    assert m["To"] == "partner@example.com" and "weekly report card" in m["Subject"] and "Test Shop" in m["From"]
    assert m.get_body(("plain",)).get_content().startswith("Test Shop: weekly report card")
    assert any(x["action"] == "email.weekly" for x in owner.get("/api/audit").json()["items"])


def test_email_is_off_checked_and_limited(owner, smtp, monkeypatch):
    for bad in ("nope", "a@b", "x@y.co\nBcc: evil@z.co", "a@b.co,c@d.co", ""):
        assert owner.post("/api/reports/weekly/email", json={"to": bad}).status_code in (400, 422)
    assert not smtp
    monkeypatch.setattr(mailer, "DAILY_LIMIT", 2)
    assert [owner.post("/api/reports/weekly/email", json={"to": "a@b.co"}).status_code for _ in range(3)] == [200, 200, 429]
    monkeypatch.delenv("PAYFLOW_SMTP_HOST")
    assert owner.post("/api/reports/weekly/email", json={"to": "a@b.co"}).status_code == 503


def test_email_failure_is_friendly(owner, smtp, monkeypatch):
    def boom(msg):
        raise OSError("down")
    monkeypatch.setattr(mailer, "_deliver", boom)
    r = owner.post("/api/reports/weekly/email", json={"to": "a@b.co"})
    assert r.status_code == 502 and "could not be sent" in r.json()["detail"] and "down" not in r.text


def test_email_an_invoice_with_its_pay_link(owner, smtp):
    iid, _ = make_invoice(owner)
    owner.put("/api/pay/settings", json={"secret_key": "sk_test_abcdefghij1234"})
    assert owner.post(f"/api/invoices/{iid}/email", json={"to": "bola@example.com"}).status_code == 200
    body = smtp[0].get_body(("plain",)).get_content()
    assert "Balance due: ₦10,000" in body and "/pay/" in body and "Hello Bola" in body


# ---------- customer pay links ----------
KEY = "sk_test_abcdefghij1234"


def fake_paystack(monkeypatch, *, status="success", currency="NGN", amount=None, invoice_id=None, calls=None):
    def f(db, method, path, body=None):
        if calls is not None:
            calls.append((method, path, body))
        if path.startswith("/transaction/initialize"):
            return {"data": {"authorization_url": "https://checkout.paystack.com/x", "reference": body["reference"]}}
        ref = path.rsplit("/", 1)[-1]
        iid = invoice_id if invoice_id is not None else int(ref.split("-")[1])
        amt = amount if amount is not None else (f.amt or 1_000_000)
        return {"data": {"status": status, "amount": amt, "currency": currency, "metadata": {"invoice_id": iid}, "customer": {"email": "p@x.co"}}}
    f.amt = None
    monkeypatch.setattr(paylinks, "_call", f)
    return f


def link(owner, iid):
    r = owner.post(f"/api/invoices/{iid}/paylink")
    assert r.status_code == 200, r.text
    return r.json()["url"].rsplit("/", 1)[-1]


def test_paylink_needs_a_key_and_a_writer(owner):
    iid, _ = make_invoice(owner)
    assert owner.post(f"/api/invoices/{iid}/paylink").status_code == 409
    assert owner.put("/api/pay/settings", json={"secret_key": "not-a-key"}).status_code == 400
    j = owner.put("/api/pay/settings", json={"secret_key": KEY}).json()
    assert j["configured"] and j["mode"] == "test" and KEY not in json.dumps(owner.get("/api/connections").json())
    assert cashier(owner).post(f"/api/invoices/{iid}/paylink").status_code == 403
    assert link(owner, iid) == link(owner, iid)                                        # same invoice, same link


def test_customer_sees_only_what_they_need(owner):
    iid, _ = make_invoice(owner, "Bola Adewale Stores")
    owner.put("/api/pay/settings", json={"secret_key": KEY})
    tok = link(owner, iid)
    anon = TestClient(app)
    v = anon.get(f"/api/pay/p/{tok}").json()
    assert v["customer"] == "Bola" and v["open_kobo"] == N(10000) and v["can_pay"] and v["business"] == "Test Shop"
    assert set(v) == {"business", "number", "customer", "total_kobo", "open_kobo", "due_date", "status", "can_pay", "min_kobo"}
    assert anon.get("/api/pay/p/not-a-real-token").status_code == 404
    assert anon.get("/api/txns").status_code == 401


def test_full_payment_flow_records_once(owner, monkeypatch):
    iid, pid = make_invoice(owner)
    owner.put("/api/pay/settings", json={"secret_key": KEY})
    tok, anon, calls = link(owner, iid), TestClient(app), []
    anon.headers["x-requested-with"] = "payflow"
    fake_paystack(monkeypatch, calls=calls)
    r = anon.post(f"/api/pay/p/{tok}/start", json={"email": "bola@example.com"})
    assert r.status_code == 200 and r.json()["url"].startswith("https://checkout.paystack.com")
    init = calls[0][2]
    assert init["amount"] == N(10000) and init["currency"] == "NGN" and init["callback_url"].endswith(f"/pay/{tok}")   # price chosen by the server
    ref = init["reference"]
    assert anon.post(f"/api/pay/p/{tok}/check", json={"reference": ref}).json()["applied"] is True
    assert anon.post(f"/api/pay/p/{tok}/check", json={"reference": ref}).json()["applied"] is False      # repeat counts once
    assert owner.get(f"/api/parties/{pid}").json()["invoices"][0]["open_kobo"] == 0
    assert owner.get("/api/reports/home").json()["cash_kobo"] == N(100000) + N(10000)
    assert anon.get(f"/api/pay/p/{tok}").json()["can_pay"] is False
    assert anon.post(f"/api/pay/p/{tok}/start", json={"email": "bola@example.com"}).status_code == 409   # already paid


def test_payment_is_refused_when_anything_does_not_match(owner, monkeypatch):
    iid, pid = make_invoice(owner)
    other, _ = make_invoice(owner, "Other Co")
    owner.put("/api/pay/settings", json={"secret_key": KEY})
    tok, anon = link(owner, iid), TestClient(app)
    ref = f"pi-{iid}-0123456789ab"
    for kw in ({"status": "failed"}, {"currency": "USD"}, {"invoice_id": other}, {"amount": 0}):
        fake_paystack(monkeypatch, **kw)
        assert anon.post(f"/api/pay/p/{tok}/check", json={"reference": ref}).status_code in (400, 402), kw
    assert owner.get(f"/api/parties/{pid}").json()["invoices"][0]["open_kobo"] == N(10000)
    assert anon.post(f"/api/pay/p/{tok}/check", json={"reference": f"pi-{other}-0123456789ab"}).status_code == 400   # another invoice's reference
    assert anon.post(f"/api/pay/p/{tok}/check", json={"reference": "whatever"}).status_code == 400


def test_partial_payment_and_overpayment_cap(owner, monkeypatch):
    iid, pid = make_invoice(owner, amount=10000)
    owner.put("/api/pay/settings", json={"secret_key": KEY})
    tok, anon, f = link(owner, iid), TestClient(app), None
    f = fake_paystack(monkeypatch)
    assert anon.post(f"/api/pay/p/{tok}/start", json={"email": "a@b.co", "amount_kobo": 5}).status_code == 400
    assert anon.post(f"/api/pay/p/{tok}/start", json={"email": "a@b.co", "amount_kobo": N(20000)}).status_code == 400
    f.amt = N(4000)
    assert anon.post(f"/api/pay/p/{tok}/check", json={"reference": f"pi-{iid}-aaaaaaaaaaaa"}).json()["applied"]
    assert owner.get(f"/api/parties/{pid}").json()["invoices"][0]["open_kobo"] == N(6000)
    f.amt = N(9000)                                                                    # pays more than is left
    anon.post(f"/api/pay/p/{tok}/check", json={"reference": f"pi-{iid}-bbbbbbbbbbbb"})
    assert owner.get(f"/api/parties/{pid}").json()["invoices"][0]["open_kobo"] == 0   # never over-recorded


def test_pay_webhook_needs_the_businesss_own_signature(owner, monkeypatch):
    iid, pid = make_invoice(owner)
    owner.put("/api/pay/settings", json={"secret_key": KEY})
    fake_paystack(monkeypatch)
    body = json.dumps({"event": "charge.success", "data": {"reference": f"pi-{iid}-cccccccccccc"}}).encode()
    anon = TestClient(app)
    assert anon.post("/api/pay/webhook", content=body).status_code == 401
    assert anon.post("/api/pay/webhook", content=body, headers={"x-paystack-signature": "00"}).status_code == 401
    sig = hmac.new(KEY.encode(), body, hashlib.sha512).hexdigest()
    assert anon.post("/api/pay/webhook", content=body, headers={"x-paystack-signature": sig}).status_code == 200
    assert owner.get(f"/api/parties/{pid}").json()["invoices"][0]["open_kobo"] == 0
    assert anon.post("/api/pay/webhook", content=body, headers={"x-paystack-signature": sig}).status_code == 200   # resend: no double count
    assert owner.get("/api/reports/home").json()["cash_kobo"] == N(100000) + N(10000)


def test_public_pages_are_rate_limited(owner):
    iid, _ = make_invoice(owner)
    owner.put("/api/pay/settings", json={"secret_key": KEY})
    tok, anon = link(owner, iid), TestClient(app)
    codes = {anon.get(f"/api/pay/p/{tok}").status_code for _ in range(40)}
    assert 429 in codes


# ---------- WhatsApp capture ----------
@pytest.fixture()
def wa(monkeypatch):
    for k, v in (("WHATSAPP_VERIFY_TOKEN", "verify-me"), ("WHATSAPP_APP_SECRET", "appsecret"), ("WHATSAPP_TOKEN", "tok"), ("WHATSAPP_PHONE_ID", "123")):
        monkeypatch.setenv(k, v)
    replies = []
    monkeypatch.setattr(whatsapp, "send", lambda to, text: replies.append((to, text)))
    whatsapp._cache.clear()
    return replies


def wa_post(client, sender, text, mid, secret="appsecret"):
    payload = {"entry": [{"changes": [{"value": {"messages": [{"id": mid, "from": sender, "type": "text", "text": {"body": text}}]}}]}]}
    raw = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    return client.post("/api/whatsapp/webhook", content=raw, headers={"x-hub-signature-256": sig})


def test_whatsapp_handshake_and_signature(owner, wa):
    anon = TestClient(app)
    r = anon.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "verify-me", "hub.challenge": "777"})
    assert r.status_code == 200 and r.text == "777"
    assert anon.get("/api/whatsapp/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "wrong", "hub.challenge": "777"}).status_code == 403
    assert wa_post(anon, "2348031234567", "hi", "m0", secret="not-the-secret").status_code == 401
    assert anon.post("/api/whatsapp/webhook", content=b"{}").status_code == 401


def test_whatsapp_sale_needs_a_yes_and_counts_once(owner, wa):
    owner.put("/api/whatsapp/link", json={"phone": "0803 123 4567"})
    anon = TestClient(app)
    party(owner, "Ade Bello")
    assert wa_post(anon, "2348031234567", "Sold 3 bags of rice to Ade, 150k", "m1").status_code == 200
    assert "Draft: Sale ₦150,000 · Ade Bello" in wa[-1][1] and "YES" in wa[-1][1]
    assert owner.get("/api/reports/home").json()["cash_kobo"] == N(100000)             # nothing saved yet
    wa_post(anon, "2348031234567", "YES", "m2")
    assert wa[-1][1].startswith("Saved ✓ Sale ₦150,000")
    assert owner.get("/api/reports/home").json()["cash_kobo"] == N(100000) + N(150000)
    n = len(wa)
    wa_post(anon, "2348031234567", "YES", "m2")                                        # Meta resends the same message
    assert len(wa) == n and owner.get("/api/reports/home").json()["cash_kobo"] == N(100000) + N(150000)
    wa_post(anon, "2348031234567", "yes", "m3")                                        # a new YES with nothing waiting
    assert "nothing waiting" in wa[-1][1]
    assert any(x["action"] == "whatsapp.entry" for x in owner.get("/api/audit").json()["items"])


def test_whatsapp_no_cancels_and_questions_are_asked(owner, wa):
    owner.put("/api/whatsapp/link", json={"phone": "+2348031234567"})
    anon = TestClient(app)
    wa_post(anon, "2348031234567", "Paid 20k for transport", "a1")
    wa_post(anon, "2348031234567", "no", "a2")
    assert "Cancelled" in wa[-1][1] and owner.get("/api/reports/home").json()["cash_kobo"] == N(100000)
    wa_post(anon, "2348031234567", "Sold some rice", "a3")
    assert "amount" in wa[-1][1] and "Draft" not in wa[-1][1]
    wa_post(anon, "2348031234567", "cash", "a4")
    assert "₦100,000" in wa[-1][1]


def test_whatsapp_ignores_strangers_and_old_drafts(owner, wa):
    anon = TestClient(app)
    wa_post(anon, "2348099999999", "Sold rice 50k", "s1")
    assert wa == []                                                                    # unknown number: no reply at all
    owner.put("/api/whatsapp/link", json={"phone": "08031234567"})
    wa_post(anon, "2348031234567", "Sold rice 50k", "s2")
    from sqlalchemy import select
    from app.db import SessionLocal
    from app.models import Setting
    with SessionLocal() as db:
        row = next(x for x in db.scalars(select(Setting)) if x.key.startswith("wa.draft."))
        d = json.loads(row.value)
        d["at"] -= 3600
        row.value = json.dumps(d)
        db.commit()
    wa_post(anon, "2348031234567", "yes", "s3")
    assert "nothing waiting" in wa[-1][1] and owner.get("/api/reports/home").json()["cash_kobo"] == N(100000)


def test_whatsapp_cashier_may_only_record_sales_and_link_rules(owner, wa):
    c = cashier(owner)
    c.put("/api/whatsapp/link", json={"phone": "08055550000"})
    anon = TestClient(app)
    wa_post(anon, "2348055550000", "Paid 5k for fuel", "c1")
    assert "sales only" in wa[-1][1]
    wa_post(anon, "2348055550000", "Sold rice 5k", "c2")
    assert "Draft: Sale" in wa[-1][1]
    assert owner.put("/api/whatsapp/link", json={"phone": "0805 555 0000"}).status_code == 409      # already someone else's
    assert owner.put("/api/whatsapp/link", json={"phone": "123"}).status_code == 400
    assert c.delete("/api/whatsapp/link").json()["linked"] is False


def test_whatsapp_off_until_configured(owner, monkeypatch):
    monkeypatch.delenv("WHATSAPP_TOKEN", raising=False)
    assert owner.put("/api/whatsapp/link", json={"phone": "08031234567"}).status_code == 503
    assert wa_post(TestClient(app), "2348031234567", "x", "z").status_code == 401


# ---------- bank feed (Mono) ----------
MONO_TXNS = [{"id": "1", "narration": "POS purchase Shoprite", "amount": 150000, "type": "debit", "date": "2026-12-05T00:00:00.000Z"},
             {"id": "2", "narration": "Transfer from Ade Bello", "amount": 2500050, "type": "credit", "date": "2026-12-06T10:00:00.000Z"},
             {"id": "3", "narration": "bad", "amount": 0, "type": "debit", "date": "2026-12-06"}]


@pytest.fixture()
def mono(monkeypatch):
    calls = []

    def f(db, method, path, body=None, params=None):
        calls.append((method, path, body, params))
        if path == "/v2/accounts/auth":
            return {"data": {"id": "mono_acc_1"}}
        if path.endswith("/transactions"):
            return {"data": MONO_TXNS if (params or {}).get("page") == 1 else [], "meta": {"total": 3, "page": params.get("page")}}
        return {"data": {"account": {"institution": {"name": "GTBank"}}}}
    monkeypatch.setattr(feeds, "_call", f)
    return calls


def test_feed_keys_are_validated_and_hidden(owner):
    assert owner.put("/api/feeds/settings", json={"secret_key": "has space"}).status_code == 400
    j = owner.put("/api/feeds/settings", json={"public_key": "test_pk_abcdefghij", "secret_key": "test_sk_abcdefghij1234"}).json()
    assert j["configured"] and "test_sk_abcdefghij1234" not in json.dumps(j) and j["secret_hint"] == "…1234"
    assert cashier(owner).get("/api/connections").json()["feeds"] is None


def test_feed_link_pull_and_review(owner, mono):
    owner.put("/api/feeds/settings", json={"public_key": "test_pk_abcdefghij", "secret_key": "test_sk_abcdefghij1234"})
    a = acct(owner, "bank")
    r = owner.post("/api/feeds/link", json={"code": "code_123456", "account_id": a}).json()
    assert r["institution"] == "GTBank" and r["links"][0]["account_id"] == a
    p = owner.post("/api/feeds/pull", json={"account_id": a, "days": 30}).json()
    assert [(x["kind"], x["amount_kobo"]) for x in p["rows"]] == [("out", 150000), ("in", 2500050)]        # zero-amount line dropped, kobo exact
    assert p["rows"][0]["date"] == "2026-12-05" and all(x["duplicate"] is False for x in p["rows"])
    assert owner.get("/api/reports/home").json()["cash_kobo"] == N(100000)                                 # a pull alone changes nothing
    assert any(c[3] and c[3].get("paginate") == "true" for c in mono)
    owner.post("/api/import/commit", json={"account_id": a, "rows": [{"date": "2026-12-05", "kind": "out", "amount_kobo": 150000, "note": "POS"}]})
    assert owner.post("/api/feeds/pull", json={"account_id": a}).json()["rows"][0]["duplicate"] is True    # already in the books: flagged
    assert owner.delete(f"/api/feeds/link/{a}").json()["links"] == []
    assert owner.post("/api/feeds/pull", json={"account_id": a}).status_code == 409


def test_feed_needs_keys_first(owner):
    a = acct(owner, "bank")
    assert owner.post("/api/feeds/link", json={"code": "code_123456", "account_id": a}).status_code == 409   # no keys yet: nothing is called


def test_feed_rejects_bad_codes(owner, mono):
    a = acct(owner, "bank")
    owner.put("/api/feeds/settings", json={"public_key": "test_pk_abcdefghij", "secret_key": "test_sk_abcdefghij1234"})
    assert owner.post("/api/feeds/link", json={"code": "bad code!", "account_id": a}).status_code == 400
    assert owner.post("/api/feeds/link", json={"code": "code_123456", "account_id": 9999}).status_code == 400
    assert cashier(owner).post("/api/feeds/pull", json={"account_id": a}).status_code == 403
