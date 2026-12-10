from flask import abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Product, Sale
from app.sales import sales_bp
from app.services.auth_service import permission_required
from app.services.sales_service import record_sale


@sales_bp.route("/", methods=["GET", "POST"])
@login_required
@permission_required("manage_sales")
def pos():
    if request.method == "POST":
        product_ids = request.form.getlist("product_id[]")
        quantities = request.form.getlist("quantity[]")
        items = []
        for pid, qty in zip(product_ids, quantities):
            if not pid or not qty:
                continue
            items.append({"product_id": pid, "quantity": qty})

        try:
            sale = record_sale(
                user_id=current_user.id,
                items=items,
                customer_name=request.form.get("customer_name", ""),
                payment_method=request.form.get("payment_method", "Cash"),
                notes=request.form.get("notes", ""),
            )
            flash(f"Bill {sale.invoice_number} completed! Stock updated automatically.", "success")
            return redirect(url_for("sales.invoice", sale_id=sale.id))
        except ValueError as exc:
            flash(str(exc), "danger")

    products = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()
    recent_sales = Sale.query.order_by(Sale.sale_date.desc(), Sale.id.desc()).limit(25).all()
    return render_template("sales/pos.html", products=products, recent_sales=recent_sales)


@sales_bp.route("/invoice/<int:sale_id>")
@login_required
@permission_required("manage_sales")
def invoice(sale_id: int):
    sale = db.session.get(Sale, sale_id)
    if not sale:
        abort(404)
    return render_template("sales/invoice.html", sale=sale)
