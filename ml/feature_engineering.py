import pandas as pd

FEATURE_COLUMNS = [
    "product_id",
    "lag_1",
    "lag_7",
    "rolling_mean_7",
    "rolling_mean_30",
    "day_of_week",
    "is_weekend",
    "month",
]


def engineer_features(daily_df: pd.DataFrame) -> pd.DataFrame:
    """Create strictly causal historical lag, rolling, and calendar features per product."""
    if daily_df.empty:
        return pd.DataFrame(columns=FEATURE_COLUMNS + ["date", "target"])

    df = daily_df.sort_values(["product_id", "date"]).copy()
    grouped = df.groupby("product_id")["quantity"]

    # Shift by 1 so today's target never leaks into its own rolling/lag features
    df["lag_1"] = grouped.shift(1).fillna(0.0)
    df["lag_7"] = grouped.shift(7).fillna(df["lag_1"])
    df["rolling_mean_7"] = grouped.transform(lambda s: s.shift(1).rolling(7, min_periods=1).mean()).fillna(0.0)
    df["rolling_mean_30"] = grouped.transform(lambda s: s.shift(1).rolling(30, min_periods=1).mean()).fillna(0.0)

    df["day_of_week"] = df["date"].dt.dayofweek
    df["is_weekend"] = (df["day_of_week"] >= 5).astype(int)
    df["month"] = df["date"].dt.month
    df["target"] = df["quantity"]
    return df


def build_single_step_feature_row(product_id: int, target_date: pd.Timestamp, history_series: list[float]) -> dict:
    """Build feature dictionary for recursive future-day forecasting."""
    n = len(history_series)
    lag_1 = float(history_series[-1]) if n >= 1 else 0.0
    lag_7 = float(history_series[-7]) if n >= 7 else lag_1
    recent_7 = history_series[-7:] if n >= 1 else [0.0]
    recent_30 = history_series[-30:] if n >= 1 else [0.0]

    dow = int(target_date.dayofweek)
    return {
        "product_id": int(product_id),
        "lag_1": lag_1,
        "lag_7": lag_7,
        "rolling_mean_7": float(sum(recent_7) / len(recent_7)),
        "rolling_mean_30": float(sum(recent_30) / len(recent_30)),
        "day_of_week": dow,
        "is_weekend": 1 if dow >= 5 else 0,
        "month": int(target_date.month),
    }
