from flask import Blueprint

forecasting_bp = Blueprint("forecasting", __name__, url_prefix="/forecasting")

from app.forecasting import routes  # noqa: E402, F401
