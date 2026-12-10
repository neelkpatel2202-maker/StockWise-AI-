# StockWise AI — Inventory & Sales Forecasting Management System

An AI-powered Inventory & Sales Forecasting Management System built with **Python (Flask Blueprints)**, **MySQL**, **Bootstrap 5**, **Plotly**, and **scikit-learn**.

Designed for small and medium-sized businesses (SMBs) with a clean zero-dummy-data start:
- **Main Admin (Shop Owner):** Full control over products, suppliers, purchases, billing, forecasting, analytics, and user management (create, edit permissions, or deactivate departed staff/managers).
- **Manager Portion:** Includes direct **CSV/Excel historical sales import**, product-level demand forecasting, reorder point & order quantity recommendations, ABC & slow-moving stock analysis, seasonal analytics, model monitoring, and PDF/Excel report exports.
- **Staff:** Scoped daily billing/POS, stock lookup, and purchase receipts.

## Quick Setup (XAMPP MySQL + Python 3.13)
1. Start **MySQL** in XAMPP Control Panel.
2. Copy `.env.example` to `.env` and adjust MySQL credentials if needed.
3. Install dependencies: `pip install -r requirements.txt`
4. Initialize database tables (no dummy data): `python scripts/init_db.py`
5. Run the app: `python run.py` and open `http://127.0.0.1:5000/setup` to create the Main Admin account.
