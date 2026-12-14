"""Products, stock and profit per item. Quantity is the sum of movements; a sale that is undone puts its stock back automatically."""
from __future__ import annotations

import re

from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import clock, ledger
from .errors import BusinessError
from .models import Product, StockMove, Txn

MAX_QTY = 1_000_000


def _live_moves():
    """A move counts unless the sale or purchase it belongs to was undone."""
    return (StockMove.txn_id.is_(None)) | (StockMove.txn_id.in_(select(Txn.id).where(Txn.voided_at.is_(None))))


def on_hand(db: Session) -> dict[int, int]:
    return {pid: q or 0 for pid, q in db.execute(select(StockMove.product_id, func.sum(StockMove.qty)).where(_live_moves()).group_by(StockMove.product_id))}


def _qty(n, label="Quantity") -> int:
    if not isinstance(n, int) or isinstance(n, bool) or n <= 0 or n > MAX_QTY:
        raise BusinessError(f"{label} must be a whole number above zero.")
    return n


def get(db: Session, pid: int) -> Product:
    p = db.get(Product, pid)
    if not p or not p.active:
        raise BusinessError("That product was not found.", status=404)
    return p


def save(db: Session, user, pid: int | None, *, name: str, unit: str, cost_kobo: int, price_kobo: int, reorder_level: int, opening_qty: int = 0, barcode: str | None = None) -> Product:
    name = name.strip()
    if not name:
        raise BusinessError("Give the product a name.")
    if cost_kobo < 0 or price_kobo < 0 or cost_kobo > ledger.MAX_KOBO or price_kobo > ledger.MAX_KOBO:
        raise BusinessError("Check the cost and price.")
    if price_kobo and cost_kobo > price_kobo * 10:
        raise BusinessError("The cost looks far higher than the price. Check both.")
    if reorder_level < 0 or reorder_level > MAX_QTY:
        raise BusinessError("Check the low-stock level.")
    code = None
    if barcode is not None:
        code = re.sub(r"[^0-9A-Za-z\-]", "", barcode)[:40]
        if code and db.scalar(select(func.count(Product.id)).where(Product.barcode == code, Product.active.is_(True), Product.id != (pid or 0))):
            raise BusinessError("Another product already uses that barcode.")
    if pid:
        p = get(db, pid)
    else:
        if db.scalar(select(func.count(Product.id)).where(func.lower(Product.name) == name.lower(), Product.active.is_(True))):
            raise BusinessError("You already have a product with that name.")
        p = Product()
        db.add(p)
    p.name, p.unit, p.cost_kobo, p.price_kobo, p.reorder_level = name[:80], (unit.strip() or "pcs")[:16], cost_kobo, price_kobo, reorder_level
    if code is not None:
        p.barcode = code
    db.flush()
    if not pid and opening_qty:
        db.add(StockMove(product_id=p.id, date=clock.today(), kind="adjust", qty=_qty(opening_qty, "Opening stock"), unit_cost_kobo=cost_kobo, note="Opening stock", created_by=user.id))
    ledger.audit(db, user.id, "product.edit" if pid else "product.add", p.name)
    return p


def retire(db: Session, user, pid: int) -> None:
    p = get(db, pid)
    p.active = False
    ledger.audit(db, user.id, "product.remove", p.name)


def sell(db: Session, user, pid: int, qty: int, *, account_id: int, party_id: int | None = None, price_kobo: int | None = None, date_=None) -> dict:
    p = get(db, pid)
    qty = _qty(qty)
    have = on_hand(db).get(p.id, 0)
    if qty > have:
        raise BusinessError(f"Only {have} {p.unit} of {p.name} in stock.", "stock", 409)
    price = p.price_kobo if price_kobo is None else price_kobo
    if price <= 0:
        raise BusinessError("Set a selling price for this product first.")
    cat = ledger.category_by_name(db, "Sales")
    t = ledger.add_txn(db, user, kind="in", amount_kobo=price * qty, account_id=account_id, date_=date_, category_id=cat.id if cat else None, party_id=party_id, note=f"{qty} × {p.name}")
    db.add(StockMove(product_id=p.id, date=t.date, kind="sale", qty=-qty, unit_price_kobo=price, unit_cost_kobo=p.cost_kobo, txn_id=t.id, created_by=user.id))
    return {"txn_id": t.id, "total_kobo": price * qty, "left": have - qty}


def restock(db: Session, user, pid: int, qty: int, *, unit_cost_kobo: int | None = None, account_id: int | None = None) -> dict:
    p = get(db, pid)
    qty = _qty(qty)
    cost = p.cost_kobo if unit_cost_kobo is None else unit_cost_kobo
    if cost < 0 or cost > ledger.MAX_KOBO:
        raise BusinessError("Check the cost.")
    txn_id = None
    if account_id and cost > 0:
        cat = ledger.category_by_name(db, "Stock and goods")
        t = ledger.add_txn(db, user, kind="out", amount_kobo=cost * qty, account_id=account_id, category_id=cat.id if cat else None, note=f"{qty} × {p.name} (restock)")
        txn_id = t.id
    if unit_cost_kobo is not None and unit_cost_kobo > 0:
        p.cost_kobo = unit_cost_kobo
    db.add(StockMove(product_id=p.id, date=clock.today(), kind="restock", qty=qty, unit_cost_kobo=cost, txn_id=txn_id, created_by=user.id))
    ledger.audit(db, user.id, "stock.restock", f"{p.name} +{qty}")
    return {"left": on_hand(db).get(p.id, 0) + qty * 0, "paid": txn_id is not None}


def adjust(db: Session, user, pid: int, delta: int, note: str) -> dict:
    p = get(db, pid)
    if not isinstance(delta, int) or delta == 0 or abs(delta) > MAX_QTY:
        raise BusinessError("Enter how many to add or remove.")
    have = on_hand(db).get(p.id, 0)
    if have + delta < 0:
        raise BusinessError(f"That would leave less than zero. You have {have}.")
    db.add(StockMove(product_id=p.id, date=clock.today(), kind="adjust", qty=delta, unit_cost_kobo=p.cost_kobo, note=(note or "Stock count")[:120], created_by=user.id))
    ledger.audit(db, user.id, "stock.adjust", f"{p.name} {delta:+d}")
    return {"left": have + delta}


def listing(db: Session) -> dict:
    qty = on_hand(db)
    since = clock.today() - timedelta(days=29)
    sold: dict[int, tuple[int, int]] = {}
    for pid, q, rev, cost in db.execute(select(StockMove.product_id, func.sum(-StockMove.qty), func.sum(-StockMove.qty * StockMove.unit_price_kobo), func.sum(-StockMove.qty * StockMove.unit_cost_kobo))
                                         .where(StockMove.kind == "sale", StockMove.date >= since, _live_moves()).group_by(StockMove.product_id)):
        sold[pid] = (q, rev - cost)
    items = []
    for p in db.scalars(select(Product).where(Product.active.is_(True)).order_by(Product.name)):
        q = qty.get(p.id, 0)
        margin = round((p.price_kobo - p.cost_kobo) * 100 / p.price_kobo) if p.price_kobo else None
        s = sold.get(p.id, (0, 0))
        status = "out" if q <= 0 else "low" if p.reorder_level and q <= p.reorder_level else "ok"
        items.append({"id": p.id, "name": p.name, "unit": p.unit, "cost_kobo": p.cost_kobo, "price_kobo": p.price_kobo, "reorder_level": p.reorder_level, "barcode": p.barcode, "qty": q, "status": status,
                      "margin_pct": margin, "value_kobo": max(q, 0) * p.cost_kobo, "sold_30d": s[0], "profit_30d_kobo": s[1]})
    return {"items": items, "summary": {"count": len(items), "stock_value_kobo": sum(i["value_kobo"] for i in items), "low": sum(1 for i in items if i["status"] == "low"), "out": sum(1 for i in items if i["status"] == "out"),
                                         "profit_30d_kobo": sum(i["profit_30d_kobo"] for i in items)}}
