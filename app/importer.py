"""Bring in an existing customer list, supplier list or product list (CSV, Excel or pasted from a sheet).

Two steps, so nothing is saved by surprise: PREVIEW shows exactly what would happen to every row, COMMIT then saves the good rows
in one go (all or nothing). Re-importing the same file is safe: names that already exist are skipped, never doubled.
An "owes you" amount becomes an opening-balance invoice. It is NOT counted as income or cost; it only means "this was already owed".
"""
from __future__ import annotations

import base64
import binascii
import csv
import io
import re
import zipfile
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock, ledger, stock
from .errors import BusinessError
from .models import Invoice, Party, Product
from .security import audit

MAX_BYTES = 3 * 1024 * 1024
MAX_ROWS = 2000
MAX_COLS = 40
PREVIEW_ROWS = 120

FIELDS = {
    "customers": [("name", "Name", True), ("phone", "Phone", False), ("owes", "Owes you now (₦)", False), ("limit", "Credit limit (₦)", False), ("note", "Note", False)],
    "suppliers": [("name", "Name", True), ("phone", "Phone", False), ("owes", "You owe them now (₦)", False), ("note", "Note", False)],
    "products": [("name", "Product", True), ("unit", "Unit", False), ("cost", "Cost price (₦)", False), ("price", "Selling price (₦)", False), ("qty", "Quantity in stock", False),
                 ("reorder", "Low-stock level", False), ("barcode", "Barcode", False)],
}
SYNONYMS = {
    "name": ["name", "customer", "customer name", "client", "client name", "supplier", "supplier name", "vendor", "company", "full name", "product", "product name", "item", "item name", "description", "goods"],
    "phone": ["phone", "phone number", "mobile", "mobile number", "tel", "telephone", "whatsapp", "contact", "contact number", "gsm"],
    "owes": ["owes", "owing", "owed", "balance", "outstanding", "amount owed", "amount owing", "opening balance", "debt", "debtor", "amount due", "due", "credit"],
    "limit": ["credit limit", "limit", "max credit"],
    "note": ["note", "notes", "remark", "remarks", "comment", "comments", "address"],
    "unit": ["unit", "units", "uom", "measure", "pack"],
    "cost": ["cost", "cost price", "buying price", "purchase price", "buy price", "unit cost", "cp"],
    "price": ["price", "selling price", "sell price", "sale price", "unit price", "retail price", "sp"],
    "qty": ["qty", "quantity", "stock", "in stock", "on hand", "opening stock", "opening qty", "available", "balance qty"],
    "reorder": ["reorder", "reorder level", "low stock", "low stock level", "minimum", "min", "min stock", "reorder point"],
    "barcode": ["barcode", "bar code", "upc", "ean", "sku", "code", "product code"],
}


# ---------- cleaning (every cell is untrusted) ----------
def clean_text(v, limit: int) -> str:
    """Plain text with control characters removed and spreadsheet-formula starters stripped (so =HYPERLINK(...) can never run when this is exported)."""
    s = "" if v is None else str(v)
    s = re.sub(r"[\x00-\x1f\x7f]", " ", s).strip()
    s = s.lstrip("=+@-\t\r ").strip() if s[:1] in "=+@-" else s
    return re.sub(r"\s+", " ", s)[:limit]


def safe_cell(v):
    """For anything written INTO a CSV/Excel file: neutralise cells a spreadsheet would treat as a formula."""
    if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + v
    return v


def parse_money(v) -> int | None:
    """₦1,500.50 / 1500 / 'N1,500' / 1500.5 → kobo. Blank → None. Raises ValueError with a plain reason."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    if isinstance(v, bool):
        raise ValueError("not a number")
    if isinstance(v, (int, float, Decimal)):
        d = Decimal(str(v))
    else:
        s = str(v).strip().lower().replace("naira", "").replace("ngn", "").replace("₦", "").replace(",", "").replace(" ", "")
        if s.startswith("n") and re.match(r"^n[\d.]", s):
            s = s[1:]
        if s.startswith("(") or s.startswith("-"):
            raise ValueError("cannot be negative")
        try:
            d = Decimal(s)
        except InvalidOperation:
            raise ValueError(f"'{str(v)[:20]}' is not an amount") from None
    if d < 0:
        raise ValueError("cannot be negative")
    k = int((d * 100).quantize(Decimal(1)))
    if k > ledger.MAX_KOBO:
        raise ValueError("that amount looks too large")
    return k


def parse_qty(v) -> int | None:
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        d = Decimal(str(v).replace(",", "").strip())
    except InvalidOperation:
        raise ValueError(f"'{str(v)[:20]}' is not a quantity") from None
    if d < 0:
        raise ValueError("cannot be negative")
    if d != d.to_integral_value():
        raise ValueError("use a whole number")
    n = int(d)
    if n > stock.MAX_QTY:
        raise ValueError("that quantity looks too large")
    return n


def clean_phone(v) -> str:
    if v is None:
        return ""
    s = str(int(v)) if isinstance(v, (int, float)) and not isinstance(v, bool) else str(v).strip()
    digits = re.sub(r"[\s\-()]", "", s)
    if re.fullmatch(r"[789]\d{9}", digits):         # Excel drops the leading 0 of a Nigerian number
        s = "0" + digits
    return re.sub(r"[^\d+()\- ]", "", s).strip()[:30]


# ---------- reading the file ----------
def _decode(raw: bytes) -> str:
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("latin-1")


def read_table(*, filename: str = "", content_b64: str = "", text: str = "") -> list[list]:
    """Rows of cells from an uploaded .csv/.xlsx or pasted text. Everything is size-limited before it is opened."""
    if text:
        if len(text.encode()) > MAX_BYTES:
            raise BusinessError("That is too much to paste. Use a file, or split it.")
        return _csv_rows(text)
    if not content_b64:
        raise BusinessError("Choose a file or paste your list first.")
    if len(content_b64) > MAX_BYTES * 4 // 3 + 16:
        raise BusinessError("That file is too big (limit 3 MB). Split it into parts.")
    try:
        raw = base64.b64decode(content_b64, validate=False)
    except (binascii.Error, ValueError):
        raise BusinessError("That file could not be read.") from None
    if len(raw) > MAX_BYTES:
        raise BusinessError("That file is too big (limit 3 MB). Split it into parts.")
    name = (filename or "").lower()
    if name.endswith((".xlsm", ".xlsb", ".xls")):
        raise BusinessError("That is an older or macro Excel format. In Excel choose Save As → CSV or Excel Workbook (.xlsx), then try again.")
    if raw[:2] == b"PK" or name.endswith(".xlsx"):
        return _xlsx_rows(raw)
    return _csv_rows(_decode(raw))


def _csv_rows(txt: str) -> list[list]:
    head = txt[:4000]
    delim = max((",", ";", "\t", "|"), key=head.count)
    try:
        rows = [r for r in csv.reader(io.StringIO(txt), delimiter=delim) if any(c.strip() for c in r)]
    except csv.Error:
        raise BusinessError("That file could not be read as a table.") from None
    return rows[: MAX_ROWS + 12]


def _xlsx_rows(raw: bytes) -> list[list]:
    try:
        z = zipfile.ZipFile(io.BytesIO(raw))
        if sum(i.file_size for i in z.infolist()) > 40 * 1024 * 1024 or len(z.infolist()) > 400:
            raise BusinessError("That Excel file is not safe to open. Save it again as CSV.")
        if any(i.filename.lower().endswith("vbaproject.bin") for i in z.infolist()):
            raise BusinessError("That workbook contains macros. Save a copy without macros, or as CSV.")
    except zipfile.BadZipFile:
        raise BusinessError("That does not look like an Excel (.xlsx) file.") from None
    from openpyxl import load_workbook
    try:
        wb = load_workbook(io.BytesIO(raw), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        rows = []
        for r in ws.iter_rows(max_col=MAX_COLS, values_only=True):
            if any(c is not None and str(c).strip() for c in r):
                rows.append(list(r))
            if len(rows) > MAX_ROWS + 12:
                break
        wb.close()
    except BusinessError:
        raise
    except Exception:
        raise BusinessError("That Excel file could not be read. Save it as CSV and try again.") from None
    return rows


# ---------- mapping and rows ----------
def _norm(h) -> str:
    return re.sub(r"[^a-z0-9 ]+", " ", str(h or "").lower()).strip()


def find_header(rows: list[list], kind: str) -> int:
    for i, r in enumerate(rows[:10]):
        cells = [_norm(c) for c in r]
        if any(c in SYNONYMS["name"] for c in cells) and sum(1 for c in cells if c) >= 1:
            return i
    return 0


def auto_map(headers: list[str], kind: str) -> dict[str, int | None]:
    norm = [_norm(h) for h in headers]
    used: set[int] = set()
    out: dict[str, int | None] = {}
    for key, _label, _req in FIELDS[kind]:
        pick = None
        for syn in SYNONYMS[key]:                       # exact match first
            for i, h in enumerate(norm):
                if h == syn and i not in used:
                    pick = i
                    break
            if pick is not None:
                break
        if pick is None:                                # then "contains"
            for syn in SYNONYMS[key]:
                for i, h in enumerate(norm):
                    if i not in used and h and len(syn) > 3 and syn in h:
                        pick = i
                        break
                if pick is not None:
                    break
        if pick is not None:
            used.add(pick)
        out[key] = pick
    return out


def _resolve(headers: list[str], mapping: dict | None, kind: str) -> dict[str, int | None]:
    auto = auto_map(headers, kind)
    if not mapping:
        return auto
    out = dict(auto)
    for key, hdr in mapping.items():
        if key not in out:
            continue
        if hdr in (None, ""):
            out[key] = None
        elif hdr in headers:
            out[key] = headers.index(hdr)
    return out


def analyse(db: Session, kind: str, rows: list[list], mapping: dict | None = None, limit: int | None = PREVIEW_ROWS) -> dict:
    if kind not in FIELDS:
        raise BusinessError("Choose what you are importing.")
    if not rows:
        raise BusinessError("That file looks empty.")
    h = find_header(rows, kind)
    headers = [str(c).strip() if c is not None else "" for c in rows[h]]
    body = rows[h + 1:]
    if len(body) > MAX_ROWS:
        raise BusinessError(f"That has {len(body):,} rows. Please import at most {MAX_ROWS:,} at a time.")
    m = _resolve(headers, mapping, kind)
    if m.get("name") is None:
        return {"kind": kind, "headers": headers, "mapping": {k: None for k in m}, "needs_mapping": True, "rows": [], "counts": {"new": 0, "duplicate": 0, "error": 0, "total": 0}}
    existing = _existing(db, kind)
    seen: set[str] = set()
    out, counts = [], {"new": 0, "duplicate": 0, "error": 0, "total": 0}
    owes_total = 0
    for n, r in enumerate(body, start=h + 2):
        cell = lambda key: (r[m[key]] if m.get(key) is not None and m[key] < len(r) else None)
        if not any(c is not None and str(c).strip() for c in r):
            continue
        counts["total"] += 1
        data, errs = {}, []
        data["name"] = clean_text(cell("name"), 80)
        if not data["name"]:
            errs.append("No name")
        for key, label, _ in FIELDS[kind][1:]:
            v = cell(key)
            try:
                if key in ("owes", "limit", "cost", "price"):
                    data[key] = parse_money(v)
                elif key in ("qty", "reorder"):
                    data[key] = parse_qty(v)
                elif key == "phone":
                    data[key] = clean_phone(v)
                elif key == "barcode":
                    data[key] = re.sub(r"[^0-9A-Za-z\-]", "", str(v if v is not None else ""))[:40]
                elif key == "unit":
                    data[key] = clean_text(v, 16) or "pcs"
                else:
                    data[key] = clean_text(v, 200)
            except ValueError as e:
                errs.append(f"{label}: {e}")
        if kind == "products" and data.get("cost") and data.get("price") and data["cost"] > data["price"] * 10:
            errs.append("The cost looks far higher than the price")
        key_ = data["name"].lower()
        status = "error" if errs else "new"
        if not errs and (key_ in existing or key_ in seen):
            status, errs = "duplicate", ["Already exists" if key_ in existing else "Repeated in this file"]
        if status == "new":
            seen.add(key_)
            owes_total += data.get("owes") or 0
        counts[status] += 1
        if limit is None or len(out) < limit or status == "error":
            out.append({"row": n, "status": status, "errors": errs, "data": data})
    return {"kind": kind, "headers": headers, "mapping": {k: (headers[v] if v is not None else None) for k, v in m.items()}, "needs_mapping": False,
            "fields": [{"key": k, "label": lbl, "required": req} for k, lbl, req in FIELDS[kind]], "rows": out, "counts": counts,
            "owes_total_kobo": owes_total, "truncated": counts["total"] > len(out)}


def _existing(db: Session, kind: str) -> set[str]:
    if kind == "products":
        return {n.lower() for n in db.scalars(select(Product.name).where(Product.active.is_(True)))}
    pk = "customer" if kind == "customers" else "supplier"
    return {n.lower() for n in db.scalars(select(Party.name).where(Party.kind == pk, Party.active.is_(True)))}


def commit(db: Session, user, kind: str, rows: list[list], mapping: dict | None = None, as_of: date | None = None) -> dict:
    a = analyse(db, kind, rows, mapping, limit=None)
    if a["needs_mapping"]:
        raise BusinessError("Tell us which column holds the name first.")
    good = [r["data"] for r in a["rows"] if r["status"] == "new"]
    if not good:
        raise BusinessError("There is nothing new to add. Rows with problems or names you already have are skipped.")
    as_of = as_of or clock.today()
    if as_of > clock.today():
        raise BusinessError("The 'as of' date cannot be in the future.")
    made, opening_total = 0, 0
    if kind == "products":
        for d in good:
            stock.save(db, user, None, name=d["name"], unit=d.get("unit") or "pcs", cost_kobo=d.get("cost") or 0, price_kobo=d.get("price") or 0,
                       reorder_level=d.get("reorder") or 0, opening_qty=d.get("qty") or 0, barcode=d.get("barcode") or "")
            made += 1
    else:
        pk = "customer" if kind == "customers" else "supplier"
        ik = "receivable" if kind == "customers" else "payable"
        for d in good:
            p = Party(name=d["name"], kind=pk, phone=d.get("phone", ""), credit_limit_kobo=d.get("limit") or 0, note=d.get("note", "")[:200])
            db.add(p)
            db.flush()
            made += 1
            if d.get("owes"):
                inv = ledger.create_invoice(db, user, kind=ik, party_id=p.id, total_kobo=d["owes"], issue=as_of, due=as_of + timedelta(days=14), note="Opening balance (imported)", force=True)
                inv.opening = True
                opening_total += d["owes"]
    audit(db, user.id, "import.sheet", f"{kind}: {made} added")
    return {"added": made, "skipped": a["counts"]["total"] - len(good), "opening_balances_kobo": opening_total}


def template_csv(kind: str) -> str:
    if kind not in FIELDS:
        raise BusinessError("Unknown template.", status=404)
    sample = {"customers": ["Ada Bakare", "08031234567", "15000", "100000", "Buys on credit"], "suppliers": ["Mama Joy Farms", "08051234567", "42000", "Pays on Fridays"],
              "products": ["Rice 50kg bag", "bag", "52000", "58000", "20", "5", "6154000012345"]}[kind]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow([lbl for _k, lbl, _r in FIELDS[kind]])
    w.writerow(sample)
    return out.getvalue()
