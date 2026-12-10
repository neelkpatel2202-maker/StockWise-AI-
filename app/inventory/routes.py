from datetime import datetime
from decimal import Decimal, InvalidOperation
from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.inventory import inventory_bp
from app.models import Category, InventoryTransaction, Product, PurchaseOrder, Supplier
from app.services.auth_service import permission_required
from app.services.inventory_service import (
    adjust_stock,
    cancel_purchase_order,
    create_category,
    create_product,
    create_purchase_order,
    receive_purchase_order,
    update_product,
)


@inventory_bp.route("/products", methods=["GET", "POST"])
@login_required
def products():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "create_category":
            if not current_user.has_permission("manage_products"):
                abort(403)
            try:
                create_category(
                    name=request.form.get("name", ""),
                    description=request.form.get("description", ""),
                )
                flash("Category created successfully.", "success")
            except ValueError as exc:
                flash(str(exc), "danger")
            return redirect(url_for("inventory.products"))

        if action == "create_product":
            if not current_user.has_permission("manage_products"):
                abort(403)
            try:
                cat_id = request.form.get("category_id", type=int)
                new_cat_name = request.form.get("new_category_name", "").strip()
                if not cat_id and new_cat_name:
                    cat = create_category(new_cat_name)
                    cat_id = cat.id
                create_product(
                    sku=request.form.get("sku", ""),
                    name=request.form.get("name", ""),
                    category_id=cat_id or 0,
                    user_id=current_user.id,
                    unit=request.form.get("unit", "pcs"),
                    cost_price=Decimal(request.form.get("cost_price", "0") or "0"),
                    selling_price=Decimal(request.form.get("selling_price", "0") or "0"),
                    opening_stock=request.form.get("opening_stock", type=int) or 0,
                    reorder_level=request.form.get("reorder_level", type=int) or 10,
                    safety_stock=request.form.get("safety_stock", type=int) or 5,
                    target_stock=request.form.get("target_stock", type=int) or 50,
                )
                flash("Product added cleanly to inventory.", "success")
            except (ValueError, InvalidOperation) as exc:
                flash(str(exc), "danger")
            return redirect(url_for("inventory.products"))

        if action == "update_product":
            if not current_user.has_permission("manage_products"):
                abort(403)
            try:
                update_product(
                    product_id=request.form.get("product_id", type=int) or 0,
                    name=request.form.get("name", ""),
                    category_id=request.form.get("category_id", type=int) or 0,
                    unit=request.form.get("unit", "pcs"),
                    cost_price=Decimal(request.form.get("cost_price", "0") or "0"),
                    selling_price=Decimal(request.form.get("selling_price", "0") or "0"),
                    reorder_level=request.form.get("reorder_level", type=int) or 0,
                    safety_stock=request.form.get("safety_stock", type=int) or 0,
                    target_stock=request.form.get("target_stock", type=int) or 0,
                )
                flash("Product updated.", "success")
            except (ValueError, InvalidOperation) as exc:
                flash(str(exc), "danger")
            return redirect(url_for("inventory.products"))

        if action == "adjust_stock":
            if not current_user.has_permission("adjust_stock"):
                abort(403)
            try:
                adjust_stock(
                    product_id=request.form.get("product_id", type=int) or 0,
                    user_id=current_user.id,
                    transaction_type=request.form.get("transaction_type", "adjustment"),
                    quantity_delta=request.form.get("quantity_delta", type=int) or 0,
                    notes=request.form.get("notes", ""),
                )
                flash("Inventory stock adjusted and logged in ledger.", "success")
            except ValueError as exc:
                flash(str(exc), "danger")
            return redirect(url_for("inventory.products"))

        if action == "toggle_product":
            if not current_user.has_permission("manage_products"):
                abort(403)
            prod = db.session.get(Product, request.form.get("product_id", type=int) or 0)
            if prod:
                prod.is_active = not prod.is_active
                db.session.commit()
                flash(f"Product '{prod.name}' status updated.", "info")
            return redirect(url_for("inventory.products"))

    search = request.args.get("q", "").strip()
    category_filter = request.args.get("category_id", type=int)
    low_only = request.args.get("low_stock") == "1"

    query = Product.query
    if search:
        like_term = f"%{search}%"
        query = query.filter(db.or_(Product.name.ilike(like_term), Product.sku.ilike(like_term)))
    if category_filter:
        query = query.filter_by(category_id=category_filter)
    if low_only:
        query = query.filter(Product.is_active.is_(True), Product.current_stock <= Product.reorder_level)

    products_list = query.order_by(Product.is_active.desc(), Product.name.asc()).all()
    categories = Category.query.order_by(Category.name.asc()).all()
    return render_template(
        "inventory/products.html",
        products=products_list,
        categories=categories,
        search=search,
        category_filter=category_filter,
        low_only=low_only,
    )


@inventory_bp.route("/purchases", methods=["GET", "POST"])
@login_required
@permission_required("manage_purchases")
def purchase_orders():
    if request.method == "POST":
        supplier_id = request.form.get("supplier_id", type=int)
        expected_raw = request.form.get("expected_date", "").strip()
        expected_date = datetime.strptime(expected_raw, "%Y-%m-%d").date() if expected_raw else None
        notes = request.form.get("notes", "")

        product_ids = request.form.getlist("product_id[]")
        quantities = request.form.getlist("quantity[]")
        unit_costs = request.form.getlist("unit_cost[]")

        items = []
        for pid, qty, cost in zip(product_ids, quantities, unit_costs):
            if not pid or not qty:
                continue
            items.append({"product_id": pid, "quantity": qty, "unit_cost": cost or "0"})

        try:
            po = create_purchase_order(
                supplier_id=supplier_id or 0,
                user_id=current_user.id,
                items=items,
                expected_date=expected_date,
                notes=notes,
            )
            flash(f"Purchase Order {po.po_number} created (stock updates only when received).", "success")
            return redirect(url_for("inventory.purchase_detail", po_id=po.id))
        except (ValueError, InvalidOperation) as exc:
            flash(str(exc), "danger")

    orders = PurchaseOrder.query.order_by(PurchaseOrder.created_at.desc()).all()
    suppliers = Supplier.query.filter_by(is_active=True).order_by(Supplier.name.asc()).all()
    products_list = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()
    prefill_product_id = request.args.get("product_id", type=int)
    prefill_qty = request.args.get("qty", type=int)
    return render_template(
        "inventory/purchases.html",
        orders=orders,
        suppliers=suppliers,
        products=products_list,
        prefill_product_id=prefill_product_id,
        prefill_qty=prefill_qty,
    )


@inventory_bp.route("/purchases/<int:po_id>", methods=["GET", "POST"])
@login_required
@permission_required("manage_purchases")
def purchase_detail(po_id: int):
    po = db.session.get(PurchaseOrder, po_id)
    if not po:
        abort(404)

    if request.method == "POST":
        action = request.form.get("action", "receive")
        if action == "cancel":
            try:
                cancel_purchase_order(po.id)
                flash(f"Purchase Order {po.po_number} cancelled.", "info")
            except ValueError as exc:
                flash(str(exc), "danger")
            return redirect(url_for("inventory.purchase_detail", po_id=po.id))

        received_map = {}
        for item in po.items:
            val = request.form.get(f"receive_{item.id}", type=int)
            received_map[item.id] = val if val is not None else 0

        try:
            receive_purchase_order(po_id=po.id, user_id=current_user.id, received_map=received_map)
            flash(f"Stock receipt recorded for {po.po_number}. Inventory updated.", "success")
        except ValueError as exc:
            flash(str(exc), "danger")
        return redirect(url_for("inventory.purchase_detail", po_id=po.id))

    return render_template("inventory/purchase_detail.html", po=po)


@inventory_bp.route("/ledger")
@login_required
def ledger():
    product_id = request.args.get("product_id", type=int)
    tx_type = request.args.get("type", "").strip()

    query = InventoryTransaction.query
    if product_id:
        query = query.filter_by(product_id=product_id)
    if tx_type:
        query = query.filter_by(transaction_type=tx_type)

    transactions = query.order_by(InventoryTransaction.created_at.desc(), InventoryTransaction.id.desc()).limit(200).all()
    products_list = Product.query.order_by(Product.name.asc()).all()
    return render_template(
        "inventory/ledger.html",
        transactions=transactions,
        products=products_list,
        selected_product_id=product_id,
        selected_type=tx_type,
    )
