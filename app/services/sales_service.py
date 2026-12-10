from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import uuid

from app.extensions import db
from app.models import InventoryTransaction, Product, Sale, SaleItem


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def record_sale(
    *,
    user_id: int,
    items: list[dict],
    customer_name: str = "",
    payment_method: str = "Cash",
    notes: str = "",
    sale_date: datetime | None = None,
) -> Sale:
    """Create a multi-item bill and deduct inventory atomically with row locking."""
    if not items:
        raise ValueError("Add at least one product to complete a sale.")

    # Aggregate quantities per product and sort by ID to avoid deadlocks under concurrency
    qty_by_product: dict[int, int] = defaultdict(int)
    for line in items:
        pid = int(line["product_id"])
        qty = int(line["quantity"])
        if qty <= 0:
            raise ValueError("Sale quantity must be greater than zero.")
        qty_by_product[pid] += qty

    sorted_pids = sorted(qty_by_product.keys())
    effective_date = sale_date or _utcnow()
    invoice_number = f"INV-{effective_date.strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

    try:
        products = (
            db.session.query(Product)
            .filter(Product.id.in_(sorted_pids))
            .order_by(Product.id.asc())
            .with_for_update()
            .all()
        )
        product_map = {p.id: p for p in products}

        if len(product_map) != len(sorted_pids):
            raise ValueError("One or more selected products do not exist.")

        sale = Sale(
            invoice_number=invoice_number,
            user_id=user_id,
            customer_name=customer_name.strip() or "Walk-in Customer",
            sale_date=effective_date,
            payment_method=payment_method.strip() or "Cash",
            source="pos",
            notes=notes.strip() or None,
        )
        db.session.add(sale)
        db.session.flush()

        total_amount = Decimal("0.00")
        for pid in sorted_pids:
            product = product_map[pid]
            qty = qty_by_product[pid]
            if not product.is_active:
                raise ValueError(f"Product '{product.name}' is inactive.")
            if product.current_stock < qty:
                raise ValueError(
                    f"Insufficient stock for '{product.name}'. Available: {product.current_stock}, Requested: {qty}."
                )

            unit_price = product.selling_price
            unit_cost = product.cost_price
            line_total = (unit_price * qty).quantize(Decimal("0.01"))
            total_amount += line_total

            product.current_stock -= qty
            db.session.add(
                SaleItem(
                    sale_id=sale.id,
                    product_id=product.id,
                    quantity=qty,
                    unit_price=unit_price,
                    unit_cost=unit_cost,
                    line_total=line_total,
                )
            )
            db.session.add(
                InventoryTransaction(
                    product_id=product.id,
                    user_id=user_id,
                    transaction_type="sale",
                    quantity_change=-qty,
                    balance_after=product.current_stock,
                    reference_type="sale",
                    reference_id=sale.id,
                    notes=f"Sold via {invoice_number}",
                    created_at=effective_date,
                )
            )

        sale.total_amount = total_amount
        db.session.commit()
        return sale
    except Exception:
        db.session.rollback()
        raise
