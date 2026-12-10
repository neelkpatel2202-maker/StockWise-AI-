import numpy as np


def compute_forecast_metrics(y_true, y_pred) -> dict[str, float]:
    """Compute MAE, RMSE, Forecast Bias, and WAPE matching the StockWise AI blueprint."""
    actual = np.asarray(y_true, dtype=float)
    pred = np.maximum(np.asarray(y_pred, dtype=float), 0.0)

    if len(actual) == 0:
        return {"mae": 0.0, "rmse": 0.0, "forecast_bias": 0.0, "wape": 0.0}

    errors = pred - actual
    abs_errors = np.abs(errors)
    mae = float(np.mean(abs_errors))
    rmse = float(np.sqrt(np.mean(errors ** 2)))
    bias = float(np.mean(errors))
    total_actual = float(np.sum(np.abs(actual)))
    wape = float(np.sum(abs_errors) / total_actual) if total_actual > 0 else 0.0

    return {
        "mae": round(mae, 4),
        "rmse": round(rmse, 4),
        "forecast_bias": round(bias, 4),
        "wape": round(wape, 4),
    }
