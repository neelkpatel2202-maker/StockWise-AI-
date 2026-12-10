from datetime import datetime, timezone
from decimal import Decimal
from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    full_name = db.Column(db.String(120), nullable=False)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    # Roles: 'admin' (Main Admin / Shop Owner), 'manager', 'staff'
    role = db.Column(db.String(20), nullable=False, default="staff", index=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    session_version = db.Column(db.Integer, nullable=False, default=1)

    # Optional granular permissions for staff users (Admin & Manager bypass via role)
    can_manage_products = db.Column(db.Boolean, nullable=False, default=False)
    can_manage_suppliers = db.Column(db.Boolean, nullable=False, default=False)
    can_manage_purchases = db.Column(db.Boolean, nullable=False, default=True)
    can_adjust_stock = db.Column(db.Boolean, nullable=False, default=False)

    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def get_id(self) -> str:
        # Embed session_version so deactivation or role/password edits immediately invalidate sessions
        return f"{self.id}:{self.session_version}"

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def is_manager_or_admin(self) -> bool:
        return self.role in ("admin", "manager")

    def has_permission(self, perm: str) -> bool:
        if not self.is_active:
            return False
        if self.role == "admin":
            return True
        if self.role == "manager":
            return perm in {
                "view_dashboard",
                "manage_products",
                "manage_suppliers",
                "manage_purchases",
                "manage_sales",
                "adjust_stock",
                "view_manager_hub",
                "import_sales",
                "run_forecast",
                "view_analytics",
                "export_reports",
            }
        # staff permissions
        if perm in {"view_dashboard", "manage_sales"}:
            return True
        return bool(getattr(self, f"can_{perm}", False))


class Category(db.Model):
    __tablename__ = "categories"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), unique=True, nullable=False)
    description = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    products = db.relationship("Product", back_populates="category", lazy="dynamic")


class Product(db.Model):
    __tablename__ = "products"

    id = db.Column(db.Integer, primary_key=True)
    sku = db.Column(db.String(64), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False, index=True)
    category_id = db.Column(db.Integer, db.ForeignKey("categories.id"), nullable=False, index=True)
    unit = db.Column(db.String(30), nullable=False, default="pcs")
    cost_price = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    selling_price = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    current_stock = db.Column(db.Integer, nullable=False, default=0)
    reorder_level = db.Column(db.Integer, nullable=False, default=10)
    safety_stock = db.Column(db.Integer, nullable=False, default=5)
    target_stock = db.Column(db.Integer, nullable=False, default=50)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)
    updated_at = db.Column(db.DateTime, nullable=False, default=utcnow, onupdate=utcnow)

    category = db.relationship("Category", back_populates="products")
    supplier_links = db.relationship("ProductSupplier", back_populates="product", cascade="all, delete-orphan")
    inventory_transactions = db.relationship("InventoryTransaction", back_populates="product", lazy="dynamic")
    forecasts = db.relationship("Forecast", back_populates="product", lazy="dynamic")

    @property
    def is_low_stock(self) -> bool:
        return self.is_active and self.current_stock <= self.reorder_level


class Supplier(db.Model):
    __tablename__ = "suppliers"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(150), unique=True, nullable=False)
    contact_person = db.Column(db.String(120), nullable=True)
    phone = db.Column(db.String(40), nullable=True)
    email = db.Column(db.String(120), nullable=True)
    address = db.Column(db.String(255), nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    product_links = db.relationship("ProductSupplier", back_populates="supplier", cascade="all, delete-orphan")
    purchase_orders = db.relationship("PurchaseOrder", back_populates="supplier", lazy="dynamic")


class ProductSupplier(db.Model):
    __tablename__ = "product_suppliers"
    __table_args__ = (
        db.UniqueConstraint("product_id", "supplier_id", name="uq_product_supplier"),
    )

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=False, index=True)
    supplier_sku = db.Column(db.String(64), nullable=True)
    supply_price = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    lead_time_days = db.Column(db.Integer, nullable=False, default=3)
    is_preferred = db.Column(db.Boolean, nullable=False, default=False)

    product = db.relationship("Product", back_populates="supplier_links")
    supplier = db.relationship("Supplier", back_populates="product_links")


class PurchaseOrder(db.Model):
    __tablename__ = "purchase_orders"

    id = db.Column(db.Integer, primary_key=True)
    po_number = db.Column(db.String(50), unique=True, nullable=False, index=True)
    supplier_id = db.Column(db.Integer, db.ForeignKey("suppliers.id"), nullable=False, index=True)
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    approved_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    order_date = db.Column(db.DateTime, nullable=False, default=utcnow)
    expected_date = db.Column(db.Date, nullable=True)
    received_date = db.Column(db.DateTime, nullable=True)
    # Statuses: 'draft', 'ordered', 'partially_received', 'received', 'cancelled'
    status = db.Column(db.String(30), nullable=False, default="ordered", index=True)
    total_amount = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    supplier = db.relationship("Supplier", back_populates="purchase_orders")
    creator = db.relationship("User", foreign_keys=[created_by])
    approver = db.relationship("User", foreign_keys=[approved_by])
    items = db.relationship("PurchaseItem", back_populates="purchase_order", cascade="all, delete-orphan")


class PurchaseItem(db.Model):
    __tablename__ = "purchase_items"

    id = db.Column(db.Integer, primary_key=True)
    purchase_order_id = db.Column(db.Integer, db.ForeignKey("purchase_orders.id"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    quantity_ordered = db.Column(db.Integer, nullable=False)
    quantity_received = db.Column(db.Integer, nullable=False, default=0)
    unit_cost = db.Column(db.Numeric(12, 2), nullable=False)
    line_total = db.Column(db.Numeric(14, 2), nullable=False)

    purchase_order = db.relationship("PurchaseOrder", back_populates="items")
    product = db.relationship("Product")


class Sale(db.Model):
    __tablename__ = "sales"

    id = db.Column(db.Integer, primary_key=True)
    invoice_number = db.Column(db.String(50), unique=True, nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    customer_name = db.Column(db.String(120), nullable=True)
    sale_date = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)
    total_amount = db.Column(db.Numeric(14, 2), nullable=False, default=Decimal("0.00"))
    payment_method = db.Column(db.String(30), nullable=False, default="Cash")
    # 'pos' for live billing, 'csv_import' for Manager historical CSV/Excel upload
    source = db.Column(db.String(20), nullable=False, default="pos", index=True)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    user = db.relationship("User")
    items = db.relationship("SaleItem", back_populates="sale", cascade="all, delete-orphan")


class SaleItem(db.Model):
    __tablename__ = "sale_items"

    id = db.Column(db.Integer, primary_key=True)
    sale_id = db.Column(db.Integer, db.ForeignKey("sales.id"), nullable=False, index=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    quantity = db.Column(db.Integer, nullable=False)
    unit_price = db.Column(db.Numeric(12, 2), nullable=False)
    unit_cost = db.Column(db.Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    line_total = db.Column(db.Numeric(14, 2), nullable=False)

    sale = db.relationship("Sale", back_populates="items")
    product = db.relationship("Product")


class InventoryTransaction(db.Model):
    __tablename__ = "inventory_transactions"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    # Types: 'purchase_receipt', 'sale', 'return', 'adjustment', 'opening_stock'
    transaction_type = db.Column(db.String(30), nullable=False, index=True)
    quantity_change = db.Column(db.Integer, nullable=False)
    balance_after = db.Column(db.Integer, nullable=False)
    reference_type = db.Column(db.String(30), nullable=True)
    reference_id = db.Column(db.Integer, nullable=True)
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow, index=True)

    product = db.relationship("Product", back_populates="inventory_transactions")
    user = db.relationship("User")


class ModelVersion(db.Model):
    __tablename__ = "model_versions"

    id = db.Column(db.Integer, primary_key=True)
    model_name = db.Column(db.String(60), nullable=False, index=True)
    version_tag = db.Column(db.String(64), nullable=False)
    artifact_path = db.Column(db.String(255), nullable=True)
    training_rows = db.Column(db.Integer, nullable=False, default=0)
    train_start_date = db.Column(db.Date, nullable=True)
    train_end_date = db.Column(db.Date, nullable=True)
    test_start_date = db.Column(db.Date, nullable=True)
    test_end_date = db.Column(db.Date, nullable=True)
    mae = db.Column(db.Float, nullable=True)
    rmse = db.Column(db.Float, nullable=True)
    forecast_bias = db.Column(db.Float, nullable=True)
    wape = db.Column(db.Float, nullable=True)
    is_active = db.Column(db.Boolean, nullable=False, default=False)
    trained_by = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    trainer = db.relationship("User")
    forecasts = db.relationship("Forecast", back_populates="model_version")


class Forecast(db.Model):
    __tablename__ = "forecasts"

    id = db.Column(db.Integer, primary_key=True)
    product_id = db.Column(db.Integer, db.ForeignKey("products.id"), nullable=False, index=True)
    model_version_id = db.Column(db.Integer, db.ForeignKey("model_versions.id"), nullable=True, index=True)
    forecast_date = db.Column(db.Date, nullable=False, index=True)
    predicted_quantity = db.Column(db.Float, nullable=False)
    horizon_days = db.Column(db.Integer, nullable=False, default=7)
    method_used = db.Column(db.String(40), nullable=False)
    generated_at = db.Column(db.DateTime, nullable=False, default=utcnow)

    product = db.relationship("Product", back_populates="forecasts")
    model_version = db.relationship("ModelVersion", back_populates="forecasts")
