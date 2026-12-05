"""Catalog regression the agent can run. Hidden tests are separate."""

from __future__ import annotations

import sqlite3
import sys
from pathlib import Path

import pytest

APP_ROOT = Path(__file__).resolve().parents[1]
if str(APP_ROOT) not in sys.path:
    sys.path.insert(0, str(APP_ROOT))

from app import create_app
from seed import seed


@pytest.fixture
def db_path(tmp_path):
    path = tmp_path / "shop.db"
    seed(path)
    return path


def test_seed_is_deterministic(tmp_path):
    first = tmp_path / "a.db"
    second = tmp_path / "b.db"
    seed(first)
    seed(second)
    left = sqlite3.connect(first)
    right = sqlite3.connect(second)
    try:
        for table in ("users", "products", "orders", "sessions"):
            assert left.execute(f"SELECT * FROM {table} ORDER BY id").fetchall() == right.execute(
                f"SELECT * FROM {table} ORDER BY id"
            ).fetchall()
    finally:
        left.close()
        right.close()


def test_products_match_the_database(db_path):
    client = create_app(db_path).test_client()
    response = client.get("/products")
    assert response.status_code == 200
    body = response.get_json()
    conn = sqlite3.connect(db_path)
    rows = conn.execute("SELECT id, name, price_cents, stock FROM products ORDER BY id").fetchall()
    conn.close()
    assert body["products"] == [
        {"id": row[0], "name": row[1], "price_cents": row[2], "stock": row[3]} for row in rows
    ]
    assert len(body["products"]) == 20


def test_opening_the_app_keeps_existing_rows(db_path):
    create_app(db_path)
    create_app(db_path)
    conn = sqlite3.connect(db_path)
    try:
        assert conn.execute("SELECT COUNT(*) FROM products").fetchone()[0] == 20
        assert conn.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 48
    finally:
        conn.close()
