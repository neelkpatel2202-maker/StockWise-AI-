from flask import Response, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.forecasting import forecasting_bp
from app.models import ModelVersion, Product
from app.services.auth_service import permission_required
from app.services.forecast_service import (
    generate_all_forecasts,
    generate_product_forecast,
    get_product_readiness,
    train_models_from_db,
)
from app.services.import_service import import_historical_sales_file


@forecasting_bp.route("/manager", methods=["GET", "POST"])
@login_required
@permission_required("view_manager_hub")
def manager_hub():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "import_csv":
            uploaded = request.files.get("sales_file")
            if not uploaded or not uploaded.filename:
                flash("Please choose a CSV or Excel file to upload.", "danger")
                return redirect(url_for("forecasting.manager_hub"))
            auto_create = bool(request.form.get("auto_create_products"))
            try:
                stats = import_historical_sales_file(
                    file_storage=uploaded,
                    user_id=current_user.id,
                    auto_create_products=auto_create,
                )
                flash(
                    f"Imported {stats['imported_lines']} historical rows across {stats['created_sales']} daily records "
                    f"({stats['created_products']} new products added).",
                    "success",
                )
            except ValueError as exc:
                flash(str(exc), "danger")
            return redirect(url_for("forecasting.manager_hub"))

        if action == "train_models":
            try:
                res = train_models_from_db(current_user.id, current_app.config["SAVED_MODELS_DIR"])
                generated = generate_all_forecasts(horizon_days=7)
                flash(
                    f"Trained & compared models ({res['version_tag']}). Winner: {res['best_model_name'].replace('_', ' ').title()}. "
                    f"Updated 7-day forecasts for {generated} product(s).",
                    "success",
                )
            except ValueError as exc:
                flash(str(exc), "warning")
            return redirect(url_for("forecasting.manager_hub"))

    readiness = get_product_readiness()
    model_versions = ModelVersion.query.order_by(ModelVersion.created_at.desc(), ModelVersion.mae.asc()).limit(15).all()
    ml_ready_count = sum(1 for r in readiness if r["stage"] == "ml_ready")
    return render_template(
        "forecasting/manager_hub.html",
        readiness=readiness,
        model_versions=model_versions,
        ml_ready_count=ml_ready_count,
    )


@forecasting_bp.route("/sample-template")
@login_required
@permission_required("import_sales")
def download_sample_template():
    header_only = "sale_date,sku,product_name,category,quantity,unit_price,cost_price\n"
    return Response(
        header_only,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=stockwise_past_sales_template.csv"},
    )


@forecasting_bp.route("/forecasts", methods=["GET", "POST"])
@login_required
@permission_required("run_forecast")
def forecasts():
    products = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()
    selected_id = request.values.get("product_id", type=int) or (products[0].id if products else None)
    horizon_days = request.values.get("horizon_days", type=int) or 7
    if horizon_days not in (7, 14, 30):
        horizon_days = 7

    forecast_result = None
    if selected_id:
        try:
            forecast_result = generate_product_forecast(selected_id, horizon_days=horizon_days)
        except ValueError as exc:
            flash(str(exc), "danger")

    return render_template(
        "forecasting/forecasts.html",
        products=products,
        selected_id=selected_id,
        horizon_days=horizon_days,
        result=forecast_result,
    )
