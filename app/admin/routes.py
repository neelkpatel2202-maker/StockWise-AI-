from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.admin import admin_bp
from app.extensions import db
from app.models import User
from app.services.auth_service import create_user, role_required


@admin_bp.route("/users", methods=["GET", "POST"])
@login_required
@role_required("admin")
def manage_users():
    if request.method == "POST":
        action = request.form.get("action", "create")

        if action == "create":
            role = request.form.get("role", "staff")
            if role not in ("manager", "staff"):
                role = "staff"
            try:
                create_user(
                    full_name=request.form.get("full_name", ""),
                    username=request.form.get("username", ""),
                    email=request.form.get("email", ""),
                    password=request.form.get("password", ""),
                    role=role,
                    can_manage_products=bool(request.form.get("can_manage_products")),
                    can_manage_suppliers=bool(request.form.get("can_manage_suppliers")),
                    can_manage_purchases=bool(request.form.get("can_manage_purchases")),
                    can_adjust_stock=bool(request.form.get("can_adjust_stock")),
                )
                flash("New team member account created successfully.", "success")
            except ValueError as exc:
                flash(str(exc), "danger")
            return redirect(url_for("admin.manage_users"))

        target_id = request.form.get("user_id", type=int)
        user = db.session.get(User, target_id) if target_id else None
        if not user:
            flash("User not found.", "danger")
            return redirect(url_for("admin.manage_users"))

        if user.id == current_user.id:
            flash("You cannot deactivate or demote your own Main Admin account here.", "warning")
            return redirect(url_for("admin.manage_users"))

        if action == "toggle_active":
            user.is_active = not user.is_active
            user.session_version += 1  # Immediately invalidate active session if deactivated
            db.session.commit()
            state_label = "reactivated" if user.is_active else "deactivated"
            flash(f"Account '{user.username}' has been {state_label}.", "success")

        elif action == "update_user":
            new_full_name = request.form.get("full_name", "").strip()
            new_role = request.form.get("role", user.role)
            new_password = request.form.get("new_password", "").strip()
            if new_full_name:
                user.full_name = new_full_name
            if new_role in ("manager", "staff"):
                user.role = new_role
            user.can_manage_products = bool(request.form.get("can_manage_products"))
            user.can_manage_suppliers = bool(request.form.get("can_manage_suppliers"))
            user.can_manage_purchases = bool(request.form.get("can_manage_purchases"))
            user.can_adjust_stock = bool(request.form.get("can_adjust_stock"))
            if new_password:
                if len(new_password) < 6:
                    flash("Replacement password must be at least 6 characters.", "danger")
                    return redirect(url_for("admin.manage_users"))
                user.set_password(new_password)
            user.session_version += 1
            db.session.commit()
            flash(f"Updated access and permissions for '{user.username}'.", "success")

        return redirect(url_for("admin.manage_users"))

    users = User.query.order_by(User.role.asc(), User.created_at.asc()).all()
    return render_template("admin/users.html", users=users)
