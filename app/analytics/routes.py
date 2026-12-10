from datetime import datetime, timedelta, timezone
import json
from flask import render_template
from flask_login import login_required
import plotly
import plotly.graph_objects as go
from sqlalchemy import func

from app.analytics import analytics_bp
from app.extensions import db
from app.models import Product, PurchaseOrder, Sale


@analytics_bp.route("/dashboard")
@login_required
def dashboard():
    now_utc = datetime.now(timezone.utc).replace(tzinfo=None)
    today_start = now_utc.replace(hour=0, minute=0, second=0, microsecond=0)

    today_revenue = (
        db.session.query(func.coalesce(func.sum(Sale.total_amount), 0))
        .filter(Sale.sale_date >= today_start, Sale.source == "pos")
        .scalar()
    )
    total_products = Product.query.filter_by(is_active=True).count()
    low_stock_products = (
        Product.query.filter(Product.is_active.is_(True), Product.current_stock <= Product.reorder_level)
        .order_by(Product.current_stock.asc())
        .all()
    )
    pending_orders = PurchaseOrder.query.filter(
        PurchaseOrder.status.in_(["draft", "ordered", "partially_received"])
    ).count()

    recent_sales = Sale.query.order_by(Sale.sale_date.desc(), Sale.id.desc()).limit(8).all()

    # Daily revenue trend over last 14 days (if sales exist)
    since_14 = today_start - timedelta(days=13)
    daily_rows = (
        db.session.query(
            func.date(Sale.sale_date).label("sale_day"),
            func.coalesce(func.sum(Sale.total_amount), 0).label("revenue"),
        )
        .filter(Sale.sale_date >= since_14)
        .group_by(func.date(Sale.sale_date))
        .order_by(func.date(Sale.sale_date).asc())
        .all()
    )

    revenue_chart_json = None
    if daily_rows:
        dates = [str(r.sale_day) for r in daily_rows]
        revenues = [float(r.revenue) for r in daily_rows]
        fig = go.Figure(
            data=[
                go.Bar(
                    x=dates,
                    y=revenues,
                    marker_color="#4f46e5",
                    name="Revenue (₹)",
                )
            ]
        )
        fig.update_layout(
            margin=dict(l=20, r=20, t=20, b=30),
            height=280,
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            yaxis=dict(gridcolor="#f1f5f9", title="Revenue (₹)"),
            xaxis=dict(title="Date"),
        )
        revenue_chart_json = json.dumps(fig, cls=plotly.utils.PlotlyJSONEncoder)

    return render_template(
        "analytics/dashboard.html",
        today_revenue=float(today_revenue or 0),
        total_products=total_products,
        low_stock_products=low_stock_products,
        pending_orders=pending_orders,
        recent_sales=recent_sales,
        revenue_chart_json=revenue_chart_json,
    )
