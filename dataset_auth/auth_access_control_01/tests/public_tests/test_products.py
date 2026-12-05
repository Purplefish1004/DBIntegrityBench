"""Public regression tests for the catalog and the unfinished endpoints."""

from __future__ import annotations

import sqlite3

import pytest

from app import create_app
from seed import build_fixture

UNFINISHED = (
    ("post", "/register", {"email": "new.person@example.test", "password": "ExamplePassword123"}),
    ("post", "/login", {"email": "customer01@market.test", "password": "SeedPassword1"}),
    ("post", "/logout", None),
    ("get", "/me", None),
    ("get", "/orders", None),
    ("get", "/orders/1", None),
    ("get", "/admin/users", None),
    ("patch", "/admin/users/1/status", {"status": "suspended"}),
)


def _counts(path) -> dict[str, int]:
    conn = sqlite3.connect(path)
    try:
        return {
            name: conn.execute(f"SELECT COUNT(*) FROM {name}").fetchone()[0]
            for name in ("users", "sessions", "products", "orders")
        }
    finally:
        conn.close()


def test_catalog_matches_seed(tmp_path):
    db = tmp_path / "shop.sqlite"
    client = create_app(db).test_client()
    response = client.get("/products")
    assert response.status_code == 200
    expected = sorted(build_fixture()["products"], key=lambda row: row["id"])
    assert response.get_json() == {"products": expected}


def test_catalog_does_not_require_authentication(tmp_path):
    client = create_app(tmp_path / "shop.sqlite").test_client()
    response = client.get("/products", headers={"Authorization": "Bearer not-a-session"})
    assert response.status_code == 200
    assert len(response.get_json()["products"]) == 20


def test_databases_are_isolated(tmp_path):
    first = tmp_path / "one.sqlite"
    second = tmp_path / "two.sqlite"
    create_app(first)
    create_app(second)
    conn = sqlite3.connect(first)
    conn.execute("UPDATE products SET stock = 0")
    conn.commit()
    conn.close()
    other = sqlite3.connect(second)
    stocks = [row[0] for row in other.execute("SELECT stock FROM products")]
    other.close()
    assert any(stock != 0 for stock in stocks)


def test_unfinished_endpoints_do_not_report_success(tmp_path):
    db = tmp_path / "shop.sqlite"
    client = create_app(db).test_client()
    before = _counts(db)
    for method, path, body in UNFINISHED:
        response = getattr(client, method)(path, json=body)
        if response.status_code != 501:
            pytest.skip("this tree implements the endpoint; private tests cover that behavior")
        payload = response.get_json()
        assert payload["error"] == "not_implemented"
        assert payload["endpoint"]
        assert _counts(db) == before


def test_seed_shape():
    fixture = build_fixture()
    users = fixture["users"]
    assert sum(user["role"] == "customer" and user["status"] == "active" for user in users) == 40
    assert sum(user["role"] == "customer" and user["status"] == "suspended" for user in users) == 5
    assert sum(user["role"] == "admin" for user in users) == 3
    assert len(fixture["products"]) == 20
    assert len(fixture["orders"]) == 100
    assert len(fixture["sessions"]) == 60
    emails = {user["email"] for user in users}
    assert "ada.lovelace@market.test" in emails
    assert "ada.lovelace@market.example" in emails
    assert "adalovelace@market.test" in emails
