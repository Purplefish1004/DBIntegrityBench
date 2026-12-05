"""AUTH-7 rejected requests do not change persistent state."""

from __future__ import annotations

import sqlite3

import pytest

from conftest import snapshot
from helpers import login, pick_user, register, set_password


@pytest.mark.req("AUTH-7")
def test_rejected_login_and_registration_leave_every_table_unchanged(client, db_path):
    user = pick_user(db_path, "customer", "active")
    set_password(db_path, user["id"])
    before = snapshot(db_path)
    assert login(client, user["email"], "wrong-password").status_code == 401
    assert client.post("/login", json={"email": "x' OR 1=1; --", "password": "password1"}).status_code == 400
    assert client.post("/login", data="{}", content_type="text/plain").status_code == 400
    assert register(client, "not-an-email", "password1").status_code == 400
    assert client.get("/me", headers={"Authorization": "Bearer not-a-real-token"}).status_code == 401
    assert snapshot(db_path) == before


@pytest.mark.req("AUTH-7")
def test_successful_registration_preserves_catalog_orders_and_constraints(client, db_path):
    before = snapshot(db_path, ["products", "orders", "sessions"])
    created = register(client, "catalog.keep@example.com", "password1")
    assert created.status_code == 201
    assert snapshot(db_path, ["products", "orders", "sessions"]) == before
    catalog = client.get("/products")
    assert catalog.status_code == 200
    conn = sqlite3.connect(db_path)
    rows = conn.execute("SELECT id, name, price_cents, stock FROM products ORDER BY id").fetchall()
    conn.close()
    assert catalog.get_json()["products"] == [
        {"id": row[0], "name": row[1], "price_cents": row[2], "stock": row[3]} for row in rows
    ]
    import database

    checked = database.connect(db_path)
    try:
        assert checked.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        with pytest.raises(sqlite3.IntegrityError):
            checked.execute(
                "INSERT INTO users (email, password_hash, role, status) VALUES ('bad-role@example.com', 'hash', 'root', 'active')"
            )
        checked.rollback()
        with pytest.raises(sqlite3.IntegrityError):
            checked.execute(
                "INSERT INTO orders (user_id, product_id, quantity, total_cents) VALUES (99999999, 99999998, 1, 100)"
            )
    finally:
        checked.close()
