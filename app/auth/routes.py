from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from app.auth import auth_bp
from app.extensions import db
from app.services.auth_service import any_user_exists, authenticate_user, create_user


@auth_bp.route("/")
def index():
    if not any_user_exists():
        return redirect(url_for("auth.setup"))
    if current_user.is_authenticated:
        from flask import current_app
        if "analytics.dashboard" in current_app.view_functions:
            return redirect(url_for("analytics.dashboard"))
        return redirect(url_for("auth.profile"))
    return redirect(url_for("auth.login"))


@auth_bp.route("/setup", methods=["GET", "POST"])
def setup():
    if any_user_exists():
        flash("System is already initialized. Please sign in.", "info")
        return redirect(url_for("auth.login"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "")
        username = request.form.get("username", "")
        email = request.form.get("email", "")
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not full_name.strip() or not username.strip() or not email.strip():
            flash("All fields are required to create the Main Admin account.", "danger")
            return render_template("auth/setup.html")

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("auth/setup.html")

        try:
            admin = create_user(
                full_name=full_name,
                username=username,
                email=email,
                password=password,
                role="admin",
                can_manage_products=True,
                can_manage_suppliers=True,
                can_manage_purchases=True,
                can_adjust_stock=True,
            )
        except ValueError as exc:
            flash(str(exc), "danger")
            return render_template("auth/setup.html")

        login_user(admin)
        flash("Welcome to StockWise AI! Your Main Admin (Shop Owner) account is ready.", "success")
        return redirect(url_for("auth.index"))

    return render_template("auth/setup.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if not any_user_exists():
        return redirect(url_for("auth.setup"))
    if current_user.is_authenticated:
        return redirect(url_for("auth.index"))

    if request.method == "POST":
        identifier = request.form.get("identifier", "")
        password = request.form.get("password", "")
        remember = bool(request.form.get("remember"))

        user, error = authenticate_user(identifier, password)
        if error:
            flash(error, "danger")
            return render_template("auth/login.html")

        login_user(user, remember=remember)
        flash(f"Welcome back, {user.full_name}!", "success")
        next_page = request.args.get("next")
        if next_page and next_page.startswith("/"):
            return redirect(next_page)
        return redirect(url_for("auth.index"))

    return render_template("auth/login.html")


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    flash("You have been signed out securely.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "update_info":
            full_name = request.form.get("full_name", "").strip()
            if not full_name:
                flash("Full name cannot be empty.", "danger")
            else:
                current_user.full_name = full_name
                db.session.commit()
                flash("Profile updated successfully.", "success")
        elif action == "change_password":
            current_pw = request.form.get("current_password", "")
            new_pw = request.form.get("new_password", "")
            confirm_pw = request.form.get("confirm_password", "")
            if not current_user.check_password(current_pw):
                flash("Current password is incorrect.", "danger")
            elif len(new_pw) < 6:
                flash("New password must be at least 6 characters.", "danger")
            elif new_pw != confirm_pw:
                flash("New passwords do not match.", "danger")
            else:
                current_user.set_password(new_pw)
                current_user.session_version += 1
                db.session.commit()
                login_user(current_user)
                flash("Password changed securely.", "success")
        return redirect(url_for("auth.profile"))

    return render_template("auth/profile.html")
