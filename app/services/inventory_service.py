from datetime import datetime, timezone
from decimal import Decimal
import uuid

from app.extensions import db
from app.models import (
    Category,
    InventoryTransaction,
    Product,
    ProductSupplier,
    PurchaseItem,
    PurchaseOrder,
    Supplier,
)


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def create_category(name: str, description: str = "") -> Category:
    clean_name = name.strip()
    if not clean_name:
        raise ValueError("Category name is required.")
    if Category.query.filter(db.func.lower(Category.name) == clean_name.lower()).first():
        raise ValueError(f"Category '{clean_name}' already exists.")
    cat = Category(name=clean_name, description=description.strip() or None)
    db.session.add(cat)
    db.session.commit()
    return cat


def create_product(
    *,
    sku: str,
    name: str,
    category_id: int,
    user_id: int,
    unit: str = "pcs",
    cost_price: Decimal = Decimal("0.00"),
    selling_price: Decimal = Decimal("0.00"),
    opening_stock: int = 0,
    reorder_level: int = 10,
    safety_stock: int = 5,
    target_stock: int = 50,
) -> Product:
    clean_sku = sku.strip().upper()
    clean_name = name.strip()
    if not clean_sku or not clean_name:
        raise ValueError("SKU and product name are required.")
    if Product.query.filter_by(sku=clean_sku).first():
        raise ValueError(f"Product with SKU '{clean_sku}' already exists.")
    if not db.session.get(Category, category_id):
        raise ValueError("Selected category does not exist.")
    if cost_price < 0 or selling_price < 0:
        raise ValueError("Prices cannot be negative.")
    if opening_stock < 0 or reorder_level < 0 or safety_stock < 0 or target_stock < 0:
        raise ValueError("Stock quantities and thresholds cannot be negative.")

    product = Product(
        sku=clean_sku,
        name=clean_name,
        category_id=category_id,
        unit=unit.strip() or "pcs",
        cost_price=cost_price,
        selling_price=selling_price,
        current_stock=opening_stock,
        reorder_level=reorder_level,
        safety_stock=safety_stock,
        target_stock=target_stock,
        is_active=True,
    )
    db.session.add(product)
    db.session.flush()

    if opening_stock > 0:
        db.session.add(
            InventoryTransaction(
                product_id=product.id,
                user_id=user_id,
                transaction_type="opening_stock",
                quantity_change=opening_stock,
                balance_after=opening_stock,
                reference_type="manual",
                reference_id=product.id,
                notes="Initial opening stock on product creation",
            )
        )

    db.session.commit()
    return product


def update_product(
    product_id: int,
    *,
    name: str,
    category_id: int,
    unit: str,
    cost_price: Decimal,
    selling_price: Decimal,
    reorder_level: int,
    safety_stock: int,
    target_stock: int,
) -> Product:
    product = db.session.get(Product, product_id)
    if not product:
        raise ValueError("Product not found.")
    if cost_price < 0 or selling_price < 0:
        raise ValueError("Prices cannot be negative.")
    if reorder_level < 0 or safety_stock < 0 or target_stock < 0:
        raise ValueError("Thresholds cannot be negative.")
    if not db.session.get(Category, category_id):
        raise ValueError("Selected category does not exist.")

    product.name = name.strip()
    product.category_id = category_id
    product.unit = unit.strip() or "pcs"
    product.cost_price = cost_price
    product.selling_price = selling_price
    product.reorder_level = reorder_level
    product.safety_stock = safety_stock
    product.target_stock = target_stock
    db.session.commit()
    return product


def adjust_stock(
    *,
    product_id: int,
    user_id: int,
    transaction_type: str,
    quantity_delta: int,
    notes: str = "",
) -> InventoryTransaction:
    if transaction_type not in ("return", "adjustment"):
        raise ValueError("Manual stock movement must be 'return' or 'adjustment'.")
    if quantity_delta == 0:
        raise ValueError("Quantity change cannot be zero.")
    if transaction_type == "return" and quantity_delta < 0:
        raise ValueError("Customer return quantity must be positive.")

    try:
        product = db.session.query(Product).filter(Product.id == product_id).with_for_update().first()
        if not product:
            raise ValueError("Product not found.")
        new_balance = product.current_stock + quantity_delta
        if new_balance < 0:
            raise ValueError(f"Insufficient stock for {product.name}. Current stock: {product.current_stock}.")

        product.current_stock = new_balance
        tx = InventoryTransaction(
            product_id=product.id,
            user_id=user_id,
            transaction_type=transaction_type,
            quantity_change=quantity_delta,
            balance_after=new_balance,
            reference_type="manual",
            notes=notes.strip() or f"Manual {transaction_type}",
        )
        db.session.add(tx)
        db.session.commit()
        return tx
    except Exception:
        db.session.rollback()
        raise


def create_purchase_order(
    *,
    supplier_id: int,
    user_id: int,
    items: list[dict],
    expected_date=None,
    notes: str = "",
) -> PurchaseOrder:
    supplier = db.session.get(Supplier, supplier_id)
    if not supplier or not supplier.is_active:
        raise ValueError("Active supplier is required.")
    if not items:
        raise ValueError("At least one product line item is required.")

    po_number = f"PO-{_utcnow().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
    po = PurchaseOrder(
        po_number=po_number,
        supplier_id=supplier.id,
        created_by=user_id,
        expected_date=expected_date,
        status="ordered",
        notes=notes.strip() or None,
    )
    db.session.add(po)
    db.session.flush()

    total_amount = Decimal("0.00")
    for line in items:
        product_id = int(line["product_id"])
        qty = int(line["quantity"])
        unit_cost = Decimal(str(line["unit_cost"]))
        if qty <= 0:
            raise ValueError("Purchase quantity must be greater than zero.")
        if unit_cost < 0:
            raise ValueError("Unit cost cannot be negative.")
        product = db.session.get(Product, product_id)
        if not product:
            raise ValueError(f"Product ID {product_id} not found.")

        line_total = (unit_cost * qty).quantize(Decimal("0.01"))
        total_amount += line_total
        db.session.add(
            PurchaseItem(
                purchase_order_id=po.id,
                product_id=product.id,
                quantity_ordered=qty,
                quantity_received=0,
                unit_cost=unit_cost,
                line_total=line_total,
            )
        )

    po.total_amount = total_amount
    db.session.commit()
    return po


def receive_purchase_order(
    *,
    po_id: int,
    user_id: int,
    received_map: dict[int, int],
) -> PurchaseOrder:
    """Increase inventory strictly on actual physical stock receipt inside an atomic transaction."""
    try:
        po = db.session.query(PurchaseOrder).filter(PurchaseOrder.id == po_id).with_for_update().first()
        if not po:
            raise ValueError("Purchase order not found.")
        if po.status in ("received", "cancelled"):
            raise ValueError(f"Cannot receive items for a purchase order with status '{po.status}'.")

        total_received_now = 0
        for item in po.items:
            receive_qty = int(received_map.get(item.id, 0))
            if receive_qty < 0:
                raise ValueError("Received quantity cannot be negative.")
            remaining = item.quantity_ordered - item.quantity_received
            if receive_qty > remaining:
                raise ValueError(
                    f"Cannot receive {receive_qty} units for {item.product.name}; only {remaining} remaining."
                )
            if receive_qty == 0:
                continue

            total_received_now += receive_qty
            product = db.session.query(Product).filter(Product.id == item.product_id).with_for_update().first()
            product.current_stock += receive_qty
            if item.unit_cost > 0:
                product.cost_price = item.unit_cost
            item.quantity_received += receive_qty

            db.session.add(
                InventoryTransaction(
                    product_id=product.id,
                    user_id=user_id,
                    transaction_type="purchase_receipt",
                    quantity_change=receive_qty,
                    balance_after=product.current_stock,
                    reference_type="purchase_order",
                    reference_id=po.id,
                    notes=f"Received against {po.po_number}",
                )
            )

        if total_received_now == 0:
            raise ValueError("Enter at least 1 unit to receive.")

        all_done = all(it.quantity_received >= it.quantity_ordered for it in po.items)
        po.status = "received" if all_done else "partially_received"
        po.received_date = _utcnow()
        po.approved_by = po.approved_by or user_id
        db.session.commit()
        return po
    except Exception:
        db.session.rollback()
        raise


def cancel_purchase_order(po_id: int) -> PurchaseOrder:
    po = db.session.get(PurchaseOrder, po_id)
    if not po:
        raise ValueError("Purchase order not found.")
    if po.status not in ("draft", "ordered"):
        raise ValueError("Only unreceived purchase orders can be cancelled.")
    po.status = "cancelled"
    db.session.commit()
    return po


def link_product_supplier(
    *,
    product_id: int,
    supplier_id: int,
    supply_price: Decimal,
    lead_time_days: int,
    supplier_sku: str = "",
    is_preferred: bool = False,
) -> ProductSupplier:
    if supply_price < 0:
        raise ValueError("Supply price cannot be negative.")
    if lead_time_days < 0:
        raise ValueError("Lead time days cannot be negative.")

    if is_preferred:
        ProductSupplier.query.filter_by(product_id=product_id).update({"is_preferred": False})

    link = ProductSupplier.query.filter_by(product_id=product_id, supplier_id=supplier_id).first()
    if link:
        link.supply_price = supply_price
        link.lead_time_days = lead_time_days
        link.supplier_sku = supplier_sku.strip() or None
        link.is_preferred = is_preferred
    else:
        link = ProductSupplier(
            product_id=product_id,
            supplier_id=supplier_id,
            supply_price=supply_price,
            lead_time_days=lead_time_days,
            supplier_sku=supplier_sku.strip() or None,
            is_preferred=is_preferred,
        )
        db.session.add(link)
    db.session.commit()
    return link
