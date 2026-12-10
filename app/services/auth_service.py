from functools import wraps
from flask import abort, flash, redirect, url_for
from flask_login import current_user
from sqlalchemy import or_

from app.extensions import db
from app.models import User


def any_user_exists() -> bool:
    return db.session.query(User.id).first() is not None


def create_user(
    *,
    full_name: str,
    username: str,
    email: str,
    password: str,
    role: str = "staff",
    can_manage_products: bool = False,
    can_manage_suppliers: bool = False,
    can_manage_purchases: bool = True,
    can_adjust_stock: bool = False,
) -> User:
    username_clean = username.strip().lower()
    email_clean = email.strip().lower()

    if User.query.filter(or_(User.username == username_clean, User.email == email_clean)).first():
        raise ValueError("A user with this username or email already exists.")

    if role not in ("admin", "manager", "staff"):
        raise ValueError("Invalid user role specified.")

    if len(password) < 6:
        raise ValueError("Password must be at least 6 characters long.")

    user = User(
        full_name=full_name.strip(),
        username=username_clean,
        email=email_clean,
        role=role,
        is_active=True,
        can_manage_products=can_manage_products,
        can_manage_suppliers=can_manage_suppliers,
        can_manage_purchases=can_manage_purchases,
        can_adjust_stock=can_adjust_stock,
    )
    user.set_password(password)
    db.session.add(user)
    db.session.commit()
    return user


def authenticate_user(identifier: str, password: str):
    key = identifier.strip().lower()
    user = User.query.filter(or_(User.username == key, User.email == key)).first()
    if not user or not user.check_password(password):
        return None, "Invalid username/email or password."
    if not user.is_active:
        return None, "This account has been deactivated by the Main Admin."
    return user, None


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login"))
            if not current_user.is_active:
                flash("Your account is deactivated.", "danger")
                return redirect(url_for("auth.login"))
            if current_user.role not in roles:
                abort(403)
            return view_func(*args, **kwargs)
        return wrapped
    return decorator


def permission_required(permission_name: str):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login"))
            if not current_user.has_permission(permission_name):
                abort(403)
            return view_func(*args, **kwargs)
        return wrapped
    return decorator
