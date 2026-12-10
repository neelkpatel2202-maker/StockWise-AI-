import pandas as pd


def aggregate_daily_sales(sales_records: list[dict]) -> pd.DataFrame:
    """
    Convert raw sale line records [{'product_id': int, 'sale_date': date, 'quantity': int}]
    into a continuous daily demand DataFrame per product without pre-launch artificial zeros.
    """
    if not sales_records:
        return pd.DataFrame(columns=["product_id", "date", "quantity"])

    df = pd.DataFrame(sales_records)
    df["date"] = pd.to_datetime(df["sale_date"]).dt.normalize()
    df["quantity"] = pd.to_numeric(df["quantity"], errors="coerce").fillna(0.0)
    df = df.groupby(["product_id", "date"], as_index=False)["quantity"].sum()

    max_date = df["date"].max()
    frames = []
    for product_id, group in df.groupby("product_id"):
        start_date = group["date"].min()
        full_dates = pd.date_range(start=start_date, end=max_date, freq="D")
        merged = (
            pd.DataFrame({"date": full_dates})
            .merge(group[["date", "quantity"]], on="date", how="left")
            .fillna({"quantity": 0.0})
        )
        merged["product_id"] = int(product_id)
        frames.append(merged[["product_id", "date", "quantity"]])

    if not frames:
        return pd.DataFrame(columns=["product_id", "date", "quantity"])
    return pd.concat(frames, ignore_index=True).sort_values(["product_id", "date"]).reset_index(drop=True)
