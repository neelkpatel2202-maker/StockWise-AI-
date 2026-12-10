from datetime import datetime
from decimal import Decimal
import io
import uuid
import pandas as pd

from app.extensions import db
from app.models import Category, Product, Sale, SaleItem


COLUMN_ALIASES = {
    "sale_date": ["sale_date", "date", "order_date", "bill_date", "transaction_date"],
    "sku": ["sku", "product_sku", "item_code", "code"],
    "product_name": ["product_name", "name", "product", "item_name", "item"],
    "category": ["category", "category_name", "dept"],
    "quantity": ["quantity", "qty", "units_sold", "units", "sold_qty"],
    "unit_price": ["unit_price", "price", "selling_price", "rate"],
    "cost_price": ["cost_price", "cost", "unit_cost"],
}


def _resolve_columns(df: pd.DataFrame) -> dict[str, str]:
    normalized = {str(c).strip().lower().replace(" ", "_"): c for c in df.columns}
    resolved = {}
    for canonical, aliases in COLUMN_ALIASES.items():
        for alias in aliases:
            if alias in normalized:
                resolved[canonical] = normalized[alias]
                break
    return resolved


def import_historical_sales_file(
    *,
    file_storage,
    user_id: int,
    auto_create_products: bool = True,
) -> dict:
    """
    Import past shop sales directly from CSV or Excel inside the Manager Portion.
    Stores records with source='csv_import' without deducting current physical inventory.
    """
    filename = (file_storage.filename or "").lower()
    raw_bytes = file_storage.read()
    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")

    buf = io.BytesIO(raw_bytes)
    if filename.endswith(".csv"):
        df = pd.read_csv(buf)
    elif filename.endswith((".xlsx", ".xls")):
        df = pd.read_excel(buf)
    else:
        raise ValueError("Unsupported file format. Please upload a .csv, .xlsx, or .xls file.")

    if df.empty:
        raise ValueError("The uploaded file has no data rows.")

    col_map = _resolve_columns(df)
    for required in ("sale_date", "quantity"):
        if required not in col_map:
            raise ValueError(f"Missing required column for '{required}'. Download the sample CSV template to check column names.")
    if "sku" not in col_map and "product_name" not in col_map:
        raise ValueError("Include at least a 'sku' or 'product_name' column to match products.")

    # Cache existing categories & products
    categories_by_name = {c.name.strip().lower(): c for c in Category.query.all()}
    products_by_sku = {p.sku.strip().upper(): p for p in Product.query.all()}
    products_by_name = {p.name.strip().lower(): p for p in Product.query.all()}

    created_products = 0
    imported_lines = 0
    grouped_sales: dict[str, list[dict]] = {}

    try:
        for idx, row in df.iterrows():
            row_num = idx + 2
            parsed_date = pd.to_datetime(row[col_map["sale_date"]], errors="coerce")
            if pd.isna(parsed_date):
                raise ValueError(f"Row {row_num}: Invalid sale date '{row[col_map['sale_date']]}'.")

            qty_raw = pd.to_numeric(row[col_map["quantity"]], errors="coerce")
            if pd.isna(qty_raw) or int(qty_raw) <= 0:
                raise ValueError(f"Row {row_num}: Quantity must be a positive integer.")
            qty = int(qty_raw)

            sku_val = str(row[col_map["sku"]]).strip().upper() if "sku" in col_map and pd.notna(row[col_map["sku"]]) else ""
            name_val = str(row[col_map["product_name"]]).strip() if "product_name" in col_map and pd.notna(row[col_map["product_name"]]) else ""
            if not sku_val and not name_val:
                raise ValueError(f"Row {row_num}: Both SKU and product name are empty.")

            unit_price_val = Decimal("0.00")
            if "unit_price" in col_map and pd.notna(row[col_map["unit_price"]]):
                unit_price_val = Decimal(str(round(float(row[col_map["unit_price"]]), 2)))
                if unit_price_val < 0:
                    raise ValueError(f"Row {row_num}: Unit price cannot be negative.")

            cost_price_val = Decimal("0.00")
            if "cost_price" in col_map and pd.notna(row[col_map["cost_price"]]):
                cost_price_val = Decimal(str(round(float(row[col_map["cost_price"]]), 2)))
                if cost_price_val < 0:
                    raise ValueError(f"Row {row_num}: Cost price cannot be negative.")

            product = products_by_sku.get(sku_val) if sku_val else None
            if not product and name_val:
                product = products_by_name.get(name_val.lower())

            if not product:
                if not auto_create_products:
                    raise ValueError(f"Row {row_num}: Product '{sku_val or name_val}' not found in catalog.")

                cat_name = "General"
                if "category" in col_map and pd.notna(row[col_map["category"]]):
                    cat_name = str(row[col_map["category"]]).strip() or "General"

                cat = categories_by_name.get(cat_name.lower())
                if not cat:
                    cat = Category(name=cat_name)
                    db.session.add(cat)
                    db.session.flush()
                    categories_by_name[cat_name.lower()] = cat

                gen_sku = sku_val or f"IMP-{uuid.uuid4().hex[:6].upper()}"
                gen_name = name_val or gen_sku
                product = Product(
                    sku=gen_sku,
                    name=gen_name,
                    category_id=cat.id,
                    unit="pcs",
                    cost_price=cost_price_val,
                    selling_price=unit_price_val,
                    current_stock=0,
                    reorder_level=10,
                    safety_stock=5,
                    target_stock=50,
                    is_active=True,
                )
                db.session.add(product)
                db.session.flush()
                products_by_sku[gen_sku] = product
                products_by_name[gen_name.lower()] = product
                created_products += 1

            effective_price = unit_price_val if unit_price_val > 0 else product.selling_price
            effective_cost = cost_price_val if cost_price_val > 0 else product.cost_price
            date_key = parsed_date.strftime("%Y-%m-%d")
            grouped_sales.setdefault(date_key, []).append(
                {
                    "product": product,
                    "qty": qty,
                    "unit_price": effective_price,
                    "unit_cost": effective_cost,
                    "dt": parsed_date.to_pydatetime(),
                }
            )
            imported_lines += 1

        created_sales = 0
        for date_key, items in grouped_sales.items():
            sale_dt = items[0]["dt"]
            inv_num = f"HIST-{date_key.replace('-', '')}-{uuid.uuid4().hex[:6].upper()}"
            sale = Sale(
                invoice_number=inv_num,
                user_id=user_id,
                customer_name="Historical CSV/Excel Import",
                sale_date=sale_dt,
                payment_method="Historical",
                source="csv_import",
                notes=f"Imported from {file_storage.filename}",
            )
            db.session.add(sale)
            db.session.flush()

            total = Decimal("0.00")
            for item in items:
                line_total = (item["unit_price"] * item["qty"]).quantize(Decimal("0.01"))
                total += line_total
                db.session.add(
                    SaleItem(
                        sale_id=sale.id,
                        product_id=item["product"].id,
                        quantity=item["qty"],
                        unit_price=item["unit_price"],
                        unit_cost=item["unit_cost"],
                        line_total=line_total,
                    )
                )
            sale.total_amount = total
            created_sales += 1

        db.session.commit()
        return {
            "imported_lines": imported_lines,
            "created_sales": created_sales,
            "created_products": created_products,
        }
    except Exception:
        db.session.rollback()
        raise
