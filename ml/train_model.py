import os
from datetime import datetime, timezone
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor

from ml.evaluate_model import compute_forecast_metrics
from ml.feature_engineering import FEATURE_COLUMNS, engineer_features
from ml.preprocess import aggregate_daily_sales


def train_and_evaluate_models(sales_records: list[dict], saved_models_dir: str) -> dict:
    """
    Train and compare Moving Average (baseline), Random Forest, and HistGradientBoosting
    using a strict time-based split (no future leakage).
    """
    daily_df = aggregate_daily_sales(sales_records)
    if daily_df.empty:
        raise ValueError("No sales history available to train models.")

    unique_dates = sorted(daily_df["date"].unique())
    if len(unique_dates) < 30:
        raise ValueError(
            f"Need at least 30 days of historical sales data for ML training (currently {len(unique_dates)} days)."
        )

    feat_df = engineer_features(daily_df)
    # Drop the very first day of each product where lag_1 wasn't available naturally
    feat_df = feat_df.sort_values(["date", "product_id"]).reset_index(drop=True)

    split_idx = max(int(len(unique_dates) * 0.8), len(unique_dates) - 7)
    split_date = pd.Timestamp(unique_dates[split_idx])

    train_df = feat_df[feat_df["date"] < split_date]
    test_df = feat_df[feat_df["date"] >= split_date]
    if train_df.empty or test_df.empty:
        raise ValueError("Insufficient date span for a time-based train/test split.")

    X_train = train_df[FEATURE_COLUMNS]
    y_train = train_df["target"]
    X_test = test_df[FEATURE_COLUMNS]
    y_test = test_df["target"]

    results = []

    # 1. Moving Average Baseline (7-day rolling mean)
    ma_preds = np.maximum(test_df["rolling_mean_7"].to_numpy(dtype=float), 0.0)
    ma_metrics = compute_forecast_metrics(y_test, ma_preds)
    results.append(
        {
            "model_name": "moving_average",
            "estimator": None,
            "metrics": ma_metrics,
        }
    )

    # 2. Random Forest Regressor
    rf = RandomForestRegressor(n_estimators=150, max_depth=10, random_state=42, n_jobs=1)
    rf.fit(X_train, y_train)
    rf_preds = np.maximum(rf.predict(X_test), 0.0)
    rf_metrics = compute_forecast_metrics(y_test, rf_preds)
    results.append(
        {
            "model_name": "random_forest",
            "estimator": rf,
            "metrics": rf_metrics,
        }
    )

    # 3. Gradient Boosting (HistGradientBoostingRegressor)
    gb = HistGradientBoostingRegressor(max_iter=150, max_depth=6, learning_rate=0.08, random_state=42)
    gb.fit(X_train, y_train)
    gb_preds = np.maximum(gb.predict(X_test), 0.0)
    gb_metrics = compute_forecast_metrics(y_test, gb_preds)
    results.append(
        {
            "model_name": "gradient_boosting",
            "estimator": gb,
            "metrics": gb_metrics,
        }
    )

    # Pick best model by lowest MAE (tie-breaker: RMSE)
    best = min(results, key=lambda r: (r["metrics"]["mae"], r["metrics"]["rmse"]))

    os.makedirs(saved_models_dir, exist_ok=True)
    version_tag = datetime.now(timezone.utc).strftime("v%Y%m%d_%H%M%S")

    for entry in results:
        entry["version_tag"] = version_tag
        if entry["estimator"] is not None:
            filename = f"{entry['model_name']}_{version_tag}.joblib"
            path = os.path.join(saved_models_dir, filename)
            joblib.dump(
                {
                    "model": entry["estimator"],
                    "feature_columns": FEATURE_COLUMNS,
                    "model_name": entry["model_name"],
                    "version_tag": version_tag,
                },
                path,
            )
            entry["artifact_path"] = path
        else:
            entry["artifact_path"] = None

    return {
        "version_tag": version_tag,
        "training_rows": int(len(train_df)),
        "train_start_date": pd.Timestamp(train_df["date"].min()).date(),
        "train_end_date": pd.Timestamp(train_df["date"].max()).date(),
        "test_start_date": pd.Timestamp(test_df["date"].min()).date(),
        "test_end_date": pd.Timestamp(test_df["date"].max()).date(),
        "best_model_name": best["model_name"],
        "models": results,
    }
