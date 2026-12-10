import os
from flask import Flask, redirect, render_template_string, url_for
from flask_login import current_user

from config import Config
from app.extensions import csrf, db, login_manager
from app.models import User


@login_manager.user_loader
def load_user(user_token: str):
    if not user_token:
        return None
    parts = user_token.split(":", 1)
    try:
        user_id = int(parts[0])
        expected_version = int(parts[1]) if len(parts) > 1 else None
    except ValueError:
        return None

    user = db.session.get(User, user_id)
    if not user or not user.is_active:
        return None
    if expected_version is not None and user.session_version != expected_version:
        return None
    return user


def create_app(config_class=Config) -> Flask:
    app = Flask(__name__)
    app.config.from_object(config_class)

    os.makedirs(app.config["SAVED_MODELS_DIR"], exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    # Register blueprints as they become available
    _register_blueprints(app)

    @app.after_request
    def apply_security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        return response

    return app


def _register_blueprints(app: Flask) -> None:
    try:
        from app.auth.routes import auth_bp
        app.register_blueprint(auth_bp)
    except ImportError:
        pass

    for mod_path, bp_name in [
        ("app.admin.routes", "admin_bp"),
        ("app.inventory.routes", "inventory_bp"),
        ("app.suppliers.routes", "suppliers_bp"),
        ("app.sales.routes", "sales_bp"),
        ("app.forecasting.routes", "forecasting_bp"),
        ("app.analytics.routes", "analytics_bp"),
    ]:
        try:
            module = __import__(mod_path, fromlist=[bp_name])
            app.register_blueprint(getattr(module, bp_name))
        except ImportError:
            pass

    if "auth" not in app.blueprints:
        @app.route("/")
        def placeholder_index():
            return render_template_string("<h1>StockWise AI initialized.</h1>")
