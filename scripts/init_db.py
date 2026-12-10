"""Initialize the MySQL database and create all 12 StockWise AI tables cleanly (zero dummy data)."""
import os
import sys
import pymysql
from dotenv import load_dotenv

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT_DIR not in sys.path:
    sys.path.insert(0, ROOT_DIR)

load_dotenv(os.path.join(ROOT_DIR, ".env"))

from app import create_app
from app.extensions import db


def ensure_mysql_database():
    host = os.getenv("MYSQL_HOST", "localhost")
    port = int(os.getenv("MYSQL_PORT", "3306"))
    user = os.getenv("MYSQL_USER", "root")
    password = os.getenv("MYSQL_PASSWORD", "")
    database = os.getenv("MYSQL_DATABASE", "stockwise_ai")

    conn = pymysql.connect(host=host, port=port, user=user, password=password, charset="utf8mb4")
    try:
        with conn.cursor() as cur:
            cur.execute(f"CREATE DATABASE IF NOT EXISTS `{database}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;")
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    explicit_url = os.getenv("DATABASE_URL", "").strip()
    if not explicit_url or explicit_url.startswith("mysql"):
        ensure_mysql_database()
    app = create_app()
    with app.app_context():
        db.create_all()
        print("StockWise AI database tables created cleanly (no dummy data seeded).")
