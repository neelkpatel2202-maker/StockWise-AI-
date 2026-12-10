from decimal import Decimal, InvalidOperation
from flask import flash, redirect, render_template, request, url_for
from flask_login import login_required

from app.extensions import db
from app.models import Product, ProductSupplier, Supplier
from app.services.auth_service import permission_required
from app.services.inventory_service import link_product_supplier
from app.suppliers import suppliers_bp


@suppliers_bp.route("/", methods=["GET", "POST"])
@login_required
@permission_required("manage_suppliers")
def list_suppliers():
    if request.method == "POST":
        action = request.form.get("action", "create")
        if action == "create":
            name = request.form.get("name", "").strip()
            if not name:
                flash("Supplier name is required.", "danger")
            elif Supplier.query.filter(db.func.lower(Supplier.name) == name.lower()).first():
                flash(f"Supplier '{name}' already exists.", "danger")
            else:
                db.session.add(
                    Supplier(
                        name=name,
                        contact_person=request.form.get("contact_person", "").strip() or None,
                        phone=request.form.get("phone", "").strip() or None,
                        email=request.form.get("email", "").strip() or None,
                        address=request.form.get("address", "").strip() or None,
                    )
                )
                db.session.commit()
                flash(f"Supplier '{name}' added.", "success")

        elif action == "link_product":
            try:
                product_id = request.form.get("product_id", type=int)
                supplier_id = request.form.get("supplier_id", type=int)
                supply_price = Decimal(request.form.get("supply_price", "0") or "0")
                lead_time_days = request.form.get("lead_time_days", type=int)
                if not product_id or not supplier_id or lead_time_days is None:
                    raise ValueError("Product, supplier, and lead time are required.")
                link_product_supplier(
                    product_id=product_id,
                    supplier_id=supplier_id,
                    supply_price=supply_price,
                    lead_time_days=lead_time_days,
                    supplier_sku=request.form.get("supplier_sku", ""),
                    is_preferred=bool(request.form.get("is_preferred")),
                )
                flash("Product-supplier mapping saved.", "success")
            except (ValueError, InvalidOperation) as exc:
                flash(str(exc), "danger")

        elif action == "toggle_active":
            supplier_id = request.form.get("supplier_id", type=int)
            sup = db.session.get(Supplier, supplier_id) if supplier_id else None
            if sup:
                sup.is_active = not sup.is_active
                db.session.commit()
                flash(f"Supplier '{sup.name}' status updated.", "success")

        return redirect(url_for("suppliers.list_suppliers"))

    suppliers = Supplier.query.order_by(Supplier.is_active.desc(), Supplier.name.asc()).all()
    products = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()
    links = ProductSupplier.query.all()
    return render_template("suppliers/index.html", suppliers=suppliers, products=products, links=links)
