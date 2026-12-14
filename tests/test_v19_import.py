"""Spreadsheet import, statements of account, barcodes. Opening balances must never count as income."""
import base64
import io
from datetime import timedelta

import pytest
from openpyxl import Workbook

from app import clock, importer
from tests.conftest import N
from tests.test_books import acct, cat, party
from tests.test_v18 import cashier, make_invoice


def b64(text: str) -> str:
    return base64.b64encode(text.encode()).decode()


def xlsx(rows) -> str:
    wb = Workbook()
    ws = wb.active
    for r in rows:
        ws.append(r)
    out = io.BytesIO()
    wb.save(out)
    return base64.b64encode(out.getvalue()).decode()


CUSTOMERS = "Customer Name,Mobile,Balance,Credit Limit,Remarks\nAda Bakare,08031234567,\"₦15,000\",100000,pays Fridays\nChike Obi,8051234567,0,,\nBad Row,0803,-500,,\n,0805,100,,\n"


def test_preview_maps_columns_and_flags_each_row(owner):
    r = owner.post("/api/import/sheet/preview", json={"kind": "customers", "text": CUSTOMERS}).json()
    assert r["mapping"] == {"name": "Customer Name", "phone": "Mobile", "owes": "Balance", "limit": "Credit Limit", "note": "Remarks"}
    st = [x["status"] for x in r["rows"]]
    assert st == ["new", "new", "error", "error"] and r["counts"] == {"new": 2, "duplicate": 0, "error": 2, "total": 4}
    assert r["rows"][0]["data"]["owes"] == N(15000) and r["owes_total_kobo"] == N(15000)
    assert r["rows"][1]["data"]["phone"] == "08051234567"                 # Excel dropped the leading 0
    assert "negative" in r["rows"][2]["errors"][0] and r["rows"][3]["errors"] == ["No name"]
    assert owner.get("/api/parties").json() == []                          # preview saves nothing


def test_commit_creates_parties_and_opening_balance_not_income(owner):
    j = owner.post("/api/import/sheet/commit", json={"kind": "customers", "text": CUSTOMERS}).json()
    assert j == {"added": 2, "skipped": 2, "opening_balances_kobo": N(15000)}
    ada = next(p for p in owner.get("/api/parties").json() if p["name"] == "Ada Bakare")
    assert ada["owed_kobo"] == N(15000) if "owed_kobo" in ada else True
    d = owner.get(f"/api/parties/{ada['id']}").json()
    assert d["owed_kobo"] == N(15000) and d["party"]["credit_limit_kobo"] == N(100000)
    pnl = owner.get("/api/reports/pnl").json()
    assert pnl["income_kobo"] == 0 and pnl["profit_kobo"] == 0              # carried-over debt is not a sale
    assert owner.get("/api/reports/home").json()["owed_to_you"]["total"] == N(15000)
    # re-importing the same file adds nothing new and does not double the balance
    r = owner.post("/api/import/sheet/commit", json={"kind": "customers", "text": CUSTOMERS})
    assert r.status_code == 400 and "nothing new" in r.json()["detail"].lower()
    assert owner.get(f"/api/parties/{ada['id']}").json()["owed_kobo"] == N(15000)
    # and the customer can pay it down
    a = acct(owner, "cash")
    assert owner.post(f"/api/parties/{ada['id']}/settle", json={"amount_kobo": N(5000), "account_id": a}).status_code == 200
    assert owner.get(f"/api/parties/{ada['id']}").json()["owed_kobo"] == N(10000)


def test_duplicates_in_file_and_existing_are_skipped(owner):
    party(owner, "Ada Bakare")
    txt = "name,phone\nAda Bakare,1\nNew Person,2\nnew person,3\n"
    r = owner.post("/api/import/sheet/preview", json={"kind": "customers", "text": txt}).json()
    assert [x["status"] for x in r["rows"]] == ["duplicate", "new", "duplicate"]
    assert owner.post("/api/import/sheet/commit", json={"kind": "customers", "text": txt}).json()["added"] == 1


def test_excel_file_and_header_detection(owner):
    content = xlsx([["Shop Stock List 2026"], [], ["Item", "Unit", "Cost Price", "Selling Price", "Qty", "Min Stock", "Barcode"], ["Rice 50kg", "bag", 52000, 58000, 20, 5, "6154000012345"], ["Sugar", "carton", 30000.5, 33000, 3.5, None, None]])
    r = owner.post("/api/import/sheet/preview", json={"kind": "products", "filename": "stock.xlsx", "content_b64": content}).json()
    assert r["mapping"]["name"] == "Item" and r["mapping"]["reorder"] == "Min Stock" and r["mapping"]["barcode"] == "Barcode"
    assert [x["status"] for x in r["rows"]] == ["new", "error"] and "whole number" in r["rows"][1]["errors"][0]
    j = owner.post("/api/import/sheet/commit", json={"kind": "products", "filename": "stock.xlsx", "content_b64": content}).json()
    assert j["added"] == 1
    item = owner.get("/api/products").json()["items"][0]
    assert item["name"] == "Rice 50kg" and item["qty"] == 20 and item["cost_kobo"] == N(52000) and item["barcode"] == "6154000012345"


def test_supplier_import_creates_payable(owner):
    owner.post("/api/import/sheet/commit", json={"kind": "suppliers", "text": "Supplier,Phone,Amount owed\nMama Joy,0805,42000\n"})
    assert owner.get("/api/reports/home").json()["you_owe"]["total"] == N(42000)
    assert owner.get("/api/reports/pnl").json()["cost_kobo"] == 0


def test_mapping_override_and_missing_name_column(owner):
    txt = "Who,How much\nAda,1000\n"
    r = owner.post("/api/import/sheet/preview", json={"kind": "customers", "text": txt}).json()
    assert r["needs_mapping"] is True
    r = owner.post("/api/import/sheet/preview", json={"kind": "customers", "text": txt, "mapping": {"name": "Who", "owes": "How much"}}).json()
    assert r["needs_mapping"] is False and r["rows"][0]["data"] == {"name": "Ada", "phone": "", "owes": N(1000), "limit": None, "note": ""}


def test_hostile_files_are_refused_or_neutralised(owner):
    # formula starters are stripped, so exports can never run them
    txt = "name,phone,note\n=HYPERLINK(\"http://evil\"),+234 80 111,@SUM(1)\n"
    r = owner.post("/api/import/sheet/preview", json={"kind": "customers", "text": txt}).json()
    d = r["rows"][0]["data"]
    assert not d["name"].startswith(("=", "+", "@")) and not d["note"].startswith("@")
    # old / macro formats, junk, oversize and bad base64
    for name in ("a.xls", "a.xlsm"):
        assert owner.post("/api/import/sheet/preview", json={"kind": "customers", "filename": name, "content_b64": b64("x")}).status_code == 400
    assert owner.post("/api/import/sheet/preview", json={"kind": "customers", "filename": "a.xlsx", "content_b64": b64("PKnot a zip")}).status_code == 400
    assert owner.post("/api/import/sheet/preview", json={"kind": "customers", "text": ""}).status_code == 400
    assert owner.post("/api/import/sheet/preview", json={"kind": "nonsense", "text": "name\nA\n"}).status_code == 400
    many = "name\n" + "\n".join(f"P{i}" for i in range(importer.MAX_ROWS + 5))
    assert owner.post("/api/import/sheet/preview", json={"kind": "customers", "text": many}).status_code == 400
    assert owner.post("/api/import/sheet/preview", json={"kind": "customers", "content_b64": "A" * 4_300_000}).status_code in (400, 422)


def test_export_neutralises_formulas_already_in_notes(owner):
    a = acct(owner, "cash")
    owner.post("/api/txns", json={"kind": "in", "amount_kobo": N(100), "account_id": a, "category_id": cat(owner, "Sales"), "note": "=cmd|' /C calc'!A0"})
    csv_text = owner.get("/api/export/transactions.csv").text
    assert "'=cmd" in csv_text and ",=cmd" not in csv_text


def test_only_people_who_can_write_may_import(owner):
    owner.post("/api/users", json={"name": "Acc", "username": "acc", "password": "acct2026!x", "role": "accountant"})
    from fastapi.testclient import TestClient
    from app.main import app
    c = TestClient(app); c.headers["x-requested-with"] = "payflow"
    c.post("/api/auth/login", json={"username": "acc", "password": "acct2026!x"})
    assert c.post("/api/import/sheet/preview", json={"kind": "customers", "text": "name\nA\n"}).status_code == 403
    assert cashier(owner).post("/api/import/sheet/commit", json={"kind": "customers", "text": "name\nA\n"}).status_code == 403


def test_templates_download_and_reimport(owner):
    for kind in ("customers", "suppliers", "products"):
        t = owner.get(f"/api/import/template/{kind}.csv")
        assert t.status_code == 200
        r = owner.post("/api/import/sheet/preview", json={"kind": kind, "text": t.text}).json()
        assert r["counts"]["new"] == 1 and r["counts"]["error"] == 0, (kind, r)
    assert owner.get("/api/import/template/other.csv").status_code == 404


# ---------- statements ----------
def test_statement_runs_the_balance_and_ages_unpaid(owner):
    a = acct(owner, "bank")
    t = clock.today()
    pid = party(owner, "Ada Bakare")
    mk = lambda total, issue, due: owner.post("/api/invoices", json={"kind": "receivable", "party_id": pid, "total_kobo": N(total), "issue_date": issue.isoformat(), "due_date": due.isoformat(), "category_id": cat(owner, "Sales")}).json()["id"]
    old = mk(10000, t - timedelta(days=80), t - timedelta(days=60))
    mk(4000, t - timedelta(days=5), t + timedelta(days=9))
    owner.post(f"/api/parties/{pid}/settle", json={"amount_kobo": N(3000), "account_id": a, "invoice_id": old, "date": (t - timedelta(days=2)).isoformat()})
    s = owner.get(f"/api/parties/{pid}/statement").json()
    assert s["brought_forward_kobo"] == 0 and s["billed_kobo"] == N(14000) and s["paid_kobo"] == N(3000) and s["balance_kobo"] == N(11000)
    assert [l["balance_kobo"] for l in s["lines"]] == [N(10000), N(14000), N(11000)]
    ag = {x["label"]: x["kobo"] for x in s["ageing"]}
    assert ag["Not yet due"] == N(4000) and ag["31–60 days late"] == N(7000) and sum(ag.values()) == N(11000)
    # a narrower period carries the earlier balance forward
    s2 = owner.get(f"/api/parties/{pid}/statement", params={"start": (t - timedelta(days=10)).isoformat()}).json()
    assert s2["brought_forward_kobo"] == N(10000) and s2["balance_kobo"] == N(11000) and len(s2["lines"]) == 2
    assert "You owe ₦11,000" in s["text"] and "INV-0001" in s["text"] and "Ada" in s["text"]
    assert owner.get("/api/parties/99999/statement").status_code == 404
    assert owner.get(f"/api/parties/{pid}/statement", params={"start": t.isoformat(), "end": (t - timedelta(days=1)).isoformat()}).status_code == 400


def test_statement_ignores_voided_and_shows_opening_balance(owner):
    inv, pid = make_invoice(owner, "Ada", amount=7000)
    owner.post("/api/import/sheet/commit", json={"kind": "customers", "text": "name,balance\nOpen Co,2500\n"})
    oc = next(p for p in owner.get("/api/parties").json() if p["name"] == "Open Co")["id"]
    s = owner.get(f"/api/parties/{oc}/statement").json()
    assert s["lines"][0]["type"] == "Opening balance" and s["balance_kobo"] == N(2500)
    assert owner.get(f"/api/parties/{pid}/statement").json()["balance_kobo"] == N(7000)
    assert owner.delete(f"/api/invoices/{inv}").status_code == 200              # voided invoices drop out
    s = owner.get(f"/api/parties/{pid}/statement").json()
    assert s["balance_kobo"] == 0 and s["lines"] == []


def test_statement_email_uses_mailer_and_is_write_only(owner, monkeypatch):
    sent = []
    from app import mailer
    monkeypatch.setattr(mailer, "_deliver", lambda m: sent.append(m))
    monkeypatch.setenv("PAYFLOW_SMTP_HOST", "s"); monkeypatch.setenv("PAYFLOW_SMTP_FROM", "a@b.co")
    pid = party(owner, "Ada Bakare")
    assert owner.post(f"/api/parties/{pid}/statement/email", json={"to": "ada@example.com"}).json() == {"sent": True}
    assert sent[0]["To"] == "ada@example.com" and "Ada" in sent[0].get_body(("plain",)).get_content()
    assert owner.post(f"/api/parties/{pid}/statement/email", json={"to": "bad address"}).status_code == 400
    assert cashier(owner).get(f"/api/parties/{pid}/statement").status_code == 403


# ---------- barcodes ----------
def test_barcode_lookup_and_uniqueness(owner):
    p = owner.post("/api/products", json={"name": "Rice", "unit": "bag", "cost_kobo": N(500), "price_kobo": N(600), "opening_qty": 5, "barcode": "6154-000012345"}).json()["id"]
    assert owner.get("/api/stock/barcode/6154-000012345").json()["id"] == p
    assert owner.get("/api/stock/barcode/999").status_code == 404
    r = owner.post("/api/products", json={"name": "Beans", "unit": "bag", "cost_kobo": N(500), "price_kobo": N(600), "barcode": "6154-000012345"})
    assert r.status_code == 400 and "barcode" in r.json()["detail"].lower()
    # editing without a barcode keeps it; the cashier can look up but never sees cost
    owner.put(f"/api/products/{p}", json={"name": "Rice 50kg", "unit": "bag", "cost_kobo": N(500), "price_kobo": N(600)})
    c = cashier(owner)
    item = c.get("/api/stock/barcode/6154-000012345").json()
    assert item["name"] == "Rice 50kg" and "cost_kobo" not in item and item["barcode"] == "6154-000012345"


def test_phone_with_spaces_keeps_its_leading_zero():
    from app.importer import clean_phone
    assert clean_phone("803 111 2222") == "08031112222"
    assert clean_phone("803-111-2222") == "08031112222"
    assert clean_phone("0803 111 2222") == "0803 111 2222"
    assert clean_phone("+234 803 111 2222") == "+234 803 111 2222"
