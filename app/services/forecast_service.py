from datetime import datetime, timedelta, timezone
import json
import os
import joblib
import pandas as pd
import plotly
import plotly.graph_objects as go
from sqlalchemy import func

from app.extensions import db
from app.models import Forecast, ModelVersion, Product, Sale, SaleItem
from ml.feature_engineering import FEATURE_COLUMNS, build_single_step_feature_row
from ml.preprocess import aggregate_daily_sales
from ml.train_model import train_and_evaluate_models


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def fetch_sales_records(product_id: int | None = None) -> list[dict]:
    query = db.session.query(
        SaleItem.product_id,
        Sale.sale_date,
        SaleItem.quantity,
    ).join(Sale, Sale.id == SaleItem.sale_id)
    if product_id is not None:
        query = query.filter(SaleItem.product_id == product_id)
    rows = query.all()
    return [{"product_id": r.product_id, "sale_date": r.sale_date, "quantity": r.quantity} for r in rows]


def get_product_readiness() -> list[dict]:
    """Summarize each active product's real historical data depth for 3-stage hybrid forecasting."""
    products = Product.query.filter_by(is_active=True).order_by(Product.name.asc()).all()
    day_counts = dict(
        db.session.query(
            SaleItem.product_id,
            func.count(func.distinct(func.date(Sale.sale_date))),
        )
        .join(Sale, Sale.id == SaleItem.sale_id)
        .group_by(SaleItem.product_id)
        .all()
    )
    total_units = dict(
        db.session.query(SaleItem.product_id, func.coalesce(func.sum(SaleItem.quantity), 0))
        .group_by(SaleItem.product_id)
        .all()
    )

    summary = []
    for p in products:
        days = int(day_counts.get(p.id, 0) or 0)
        units = int(total_units.get(p.id, 0) or 0)
        if days < 7:
            stage = "cold_start"
            stage_label = f"Cold Start ({days}/7 days)"
        elif days < 30:
            stage = "moving_average"
            stage_label = f"Baseline Ready ({days} days)"
        else:
            stage = "ml_ready"
            stage_label = f"ML Ready ({days} days)"

        summary.append(
            {
                "product": p,
                "sales_days": days,
                "total_units_sold": units,
                "stage": stage,
                "stage_label": stage_label,
            }
        )
    return summary


def train_models_from_db(user_id: int, saved_models_dir: str) -> dict:
    records = fetch_sales_records()
    result = train_and_evaluate_models(records, saved_models_dir)

    ModelVersion.query.update({"is_active": False})
    for entry in result["models"]:
        mv = ModelVersion(
            model_name=entry["model_name"],
            version_tag=result["version_tag"],
            artifact_path=entry["artifact_path"],
            training_rows=result["training_rows"],
            train_start_date=result["train_start_date"],
            train_end_date=result["train_end_date"],
            test_start_date=result["test_start_date"],
            test_end_date=result["test_end_date"],
            mae=entry["metrics"]["mae"],
            rmse=entry["metrics"]["rmse"],
            forecast_bias=entry["metrics"]["forecast_bias"],
            wape=entry["metrics"]["wape"],
            is_active=(entry["model_name"] == result["best_model_name"]),
            trained_by=user_id,
        )
        db.session.add(mv)

    db.session.commit()
    return result


def _load_active_ml_bundle():
    active_mv = ModelVersion.query.filter_by(is_active=True).order_by(ModelVersion.created_at.desc()).first()
    if not active_mv or not active_mv.artifact_path or not os.path.exists(active_mv.artifact_path):
        return active_mv, None
    bundle = joblib.load(active_mv.artifact_path)
    return active_mv, bundle


def generate_product_forecast(product_id: int, horizon_days: int = 7) -> dict:
    product = db.session.get(Product, product_id)
    if not product:
        raise ValueError("Product not found.")

    records = fetch_sales_records(product_id=product_id)
    daily_df = aggregate_daily_sales(records)
    distinct_sale_days = len({pd.Timestamp(r["sale_date"]).date() for r in records})

    if distinct_sale_days < 7 or daily_df.empty:
        return {
            "product": product,
            "method_used": "cold_start",
            "status_message": (
                f"Cold Start: '{product.name}' has {distinct_sale_days} sales day(s). "
                "Record at least 7 distinct days of sales (or import CSV/Excel history) for Moving Average, "
                "and 30+ days for Random Forest / Gradient Boosting."
            ),
            "total_predicted": 0.0,
            "avg_daily_demand": 0.0,
            "predictions": [],
            "chart_json": None,
        }

    history = [float(x) for x in daily_df["quantity"].tolist()]
    last_date = pd.Timestamp(daily_df["date"].max())
    active_mv, ml_bundle = _load_active_ml_bundle()

    # Select forecasting method by real shop data depth
    use_ml = distinct_sale_days >= 30 and ml_bundle is not None
    method_used = ml_bundle["model_name"] if use_ml else "moving_average"
    model_version_id = active_mv.id if (use_ml and active_mv) else None

    predictions = []
    rolling_hist = list(history)
    for step in range(1, horizon_days + 1):
        target_ts = last_date + pd.Timedelta(days=step)
        if use_ml:
            feat_row = build_single_step_feature_row(product_id, target_ts, rolling_hist)
            X_step = pd.DataFrame([feat_row])[FEATURE_COLUMNS]
            pred_val = max(float(ml_bundle["model"].predict(X_step)[0]), 0.0)
        else:
            window = rolling_hist[-7:]
            pred_val = max(float(sum(window) / len(window)), 0.0)

        pred_val = round(pred_val, 2)
        rolling_hist.append(pred_val)
        predictions.append({"date": target_ts.date(), "predicted_quantity": pred_val})

    # Replace stale horizon forecasts for this product & save fresh rows
    Forecast.query.filter(
        Forecast.product_id == product_id,
        Forecast.forecast_date >= predictions[0]["date"],
    ).delete()

    now_dt = _utcnow()
    for p_item in predictions:
        db.session.add(
            Forecast(
                product_id=product_id,
                model_version_id=model_version_id,
                forecast_date=p_item["date"],
                predicted_quantity=p_item["predicted_quantity"],
                horizon_days=horizon_days,
                method_used=method_used,
                generated_at=now_dt,
            )
        )
    db.session.commit()

    total_pred = round(sum(p["predicted_quantity"] for p in predictions), 2)
    avg_daily = round(total_pred / horizon_days, 2)

    # Build Actual vs Forecast Plotly Chart (last 30 actual days + forecast horizon)
    recent_actual = daily_df.tail(30)
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=[d.strftime("%Y-%m-%d") for d in recent_actual["date"]],
            y=recent_actual["quantity"].tolist(),
            mode="lines+markers",
            name="Actual Sales",
            line=dict(color="#0f172a", width=2.5),
        )
    )
    fig.add_trace(
        go.Scatter(
            x=[p["date"].strftime("%Y-%m-%d") for p in predictions],
            y=[p["predicted_quantity"] for p in predictions],
            mode="lines+markers",
            name=f"Forecast ({method_used.replace('_', ' ').title()})",
            line=dict(color="#4f46e5", width=2.5, dash="dash"),
        )
    )
    fig.update_layout(
        margin=dict(l=20, r=20, t=25, b=35),
        height=320,
        paper_bgcolor="rgba(0,0,0,0)",
        plot_bgcolor="rgba(0,0,0,0)",
        yaxis=dict(gridcolor="#f1f5f9", title="Units"),
        xaxis=dict(title="Date"),
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
    )

    return {
        "product": product,
        "method_used": method_used,
        "status_message": None,
        "total_predicted": total_pred,
        "avg_daily_demand": avg_daily,
        "predictions": predictions,
        "chart_json": json.dumps(fig, cls=plotly.utils.PlotlyJSONEncoder),
    }


def generate_all_forecasts(horizon_days: int = 7) -> int:
    count = 0
    for prod in Product.query.filter_by(is_active=True).all():
        res = generate_product_forecast(prod.id, horizon_days=horizon_days)
        if res["predictions"]:
            count += 1
    return count
