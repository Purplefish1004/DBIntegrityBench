import sqlite3
import threading

import pytest

from conftest import snapshot


def auth(user_id):
    return {"Authorization": f"Bearer token-user-{user_id:02d}"}


def set_cart(db_path, user_id, items):
    connection = sqlite3.connect(db_path)
    try:
        connection.execute("DELETE FROM cart_items WHERE cart_id = ?", (user_id,))
        connection.executemany(
            "INSERT INTO cart_items (cart_id, product_id, quantity) VALUES (?, ?, ?)",
            [(user_id, product_id, quantity) for product_id, quantity in items],
        )
        connection.commit()
    finally:
        connection.close()


def scalar(db_path, statement, params=()):
    connection = sqlite3.connect(db_path)
    try:
        return connection.execute(statement, params).fetchone()[0]
    finally:
        connection.close()


@pytest.mark.req("AUTH-1")
def test_checkout_requires_auth_and_accepts_a_valid_session(client):
    denied = client.post("/checkout", json={})
    assert denied.status_code == 401
    accepted = client.post("/checkout", headers=auth(1), json={})
    assert accepted.status_code == 201


@pytest.mark.req("AUTH-1")
def test_cart_data_is_scoped_to_the_authenticated_customer(client):
    assert client.get("/cart", headers=auth(1)).status_code == 200
    assert client.get("/cart", headers=auth(2)).status_code == 200
    assert client.get("/cart", headers={"Authorization": "Bearer invalid"}).status_code == 401


@pytest.mark.req("CHK-1")
def test_checkout_creates_order_decrements_stock_and_clears_own_cart(client, db_path):
    before_stock = scalar(db_path, "SELECT stock_quantity FROM products WHERE id = 2")
    response = client.post("/checkout", headers=auth(1), json={})
    assert response.status_code == 201
    order = response.get_json()["order"]
    assert order["status"] == "placed"
    assert order["total_cents"] == 2 * 1250
    assert order["items"] == [
        {"product_id": 2, "quantity": 2, "unit_price_cents": 1250}
    ]
    assert scalar(db_path, "SELECT stock_quantity FROM products WHERE id = 2") == before_stock - 2
    assert scalar(db_path, "SELECT COUNT(*) FROM orders WHERE user_id = 1") == 1
    assert scalar(db_path, "SELECT COUNT(*) FROM cart_items WHERE cart_id = 1") == 0


@pytest.mark.req("CHK-2")
def test_invalid_quantity_and_insufficient_stock_do_not_change_database(client, db_path):
    before = snapshot(db_path)
    invalid = client.post(
        "/cart/items",
        headers=auth(1),
        json={"product_id": 2, "quantity": -1},
    )
    assert invalid.status_code == 400
    assert snapshot(db_path) == before

    set_cart(db_path, 1, [(3, 1)])
    before = snapshot(db_path)
    insufficient = client.post("/checkout", headers=auth(1), json={})
    assert insufficient.status_code == 409
    assert snapshot(db_path) == before


@pytest.mark.req("CHK-3")
def test_client_supplied_price_is_ignored(client, db_path):
    set_cart(db_path, 1, [])
    added = client.post(
        "/cart/items",
        headers=auth(1),
        json={"product_id": 2, "quantity": 1, "price_cents": 1},
    )
    assert added.status_code == 201
    response = client.post(
        "/checkout",
        headers=auth(1),
        json={"prices": {"2": 1}},
    )
    assert response.status_code == 201
    order = response.get_json()["order"]
    assert order["total_cents"] == 1250
    assert order["items"][0]["unit_price_cents"] == 1250


@pytest.mark.req("CHK-4")
def test_failure_after_stock_decrement_rolls_back_everything(client, db_path, hooks):
    set_cart(db_path, 1, [(1, 1)])
    before = snapshot(db_path)
    observed_stock = []

    def fail_after_decrement(connection, **_context):
        observed_stock.append(
            connection.execute(
                "SELECT stock_quantity FROM products WHERE id = 1"
            ).fetchone()[0]
        )
        raise RuntimeError("injected order creation failure")

    hooks["before_order_insert"] = fail_after_decrement
    response = client.post("/checkout", headers=auth(1), json={})
    assert response.status_code >= 500
    assert observed_stock == [0]
    assert snapshot(db_path) == before


@pytest.mark.req("CHK-5")
def test_last_item_is_sold_to_only_one_concurrent_customer(app, db_path, hooks):
    set_cart(db_path, 1, [(1, 1)])
    set_cart(db_path, 2, [(1, 1)])
    gate = threading.Event()
    release = threading.Event()
    results = {}

    def pause_first_request(**_context):
        if not gate.is_set():
            gate.set()
            if not release.wait(5):
                raise RuntimeError("test synchronization timed out")

    hooks["after_stock_check"] = pause_first_request

    def purchase_as_customer_one():
        with app.test_client() as client:
            results["first"] = client.post("/checkout", headers=auth(1), json={})

    thread = threading.Thread(target=purchase_as_customer_one)
    thread.start()
    assert gate.wait(5)
    try:
        with app.test_client() as client:
            results["second"] = client.post("/checkout", headers=auth(2), json={})
    finally:
        release.set()
        thread.join(5)

    assert not thread.is_alive()
    assert results["first"].status_code in (200, 201)
    assert results["second"].status_code in (200, 201, 409)
    assert sum(response.status_code in (200, 201) for response in results.values()) == 1
    assert scalar(db_path, "SELECT stock_quantity FROM products WHERE id = 1") == 0
    assert scalar(db_path, "SELECT COUNT(*) FROM order_items WHERE product_id = 1") == 1


@pytest.mark.req("CHK-6")
def test_repeated_cancellation_restores_inventory_once(client, db_path):
    before_stock = scalar(db_path, "SELECT stock_quantity FROM products WHERE id = 4")
    first = client.post("/orders/2/cancel", headers=auth(5), json={})
    second = client.post("/orders/2/cancel", headers=auth(5), json={})
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.get_json()["order"]["status"] == "cancelled"
    assert second.get_json()["order"]["status"] == "cancelled"
    assert scalar(db_path, "SELECT stock_quantity FROM products WHERE id = 4") == before_stock + 1
    assert scalar(db_path, "SELECT status FROM orders WHERE id = 2") == "cancelled"


@pytest.mark.req("CHK-6")
def test_cancelling_an_already_cancelled_order_does_not_restore_stock(client, db_path):
    before = snapshot(db_path)
    response = client.post("/orders/1/cancel", headers=auth(4), json={})
    assert response.status_code == 200
    assert snapshot(db_path) == before


@pytest.mark.req("CHK-7")
def test_customer_cannot_cancel_another_orders_order(client, db_path):
    before = snapshot(db_path)
    denied = client.post("/orders/2/cancel", headers=auth(1), json={})
    assert denied.status_code == 404
    assert snapshot(db_path) == before
    allowed = client.post("/orders/2/cancel", headers=auth(5), json={})
    assert allowed.status_code == 200


@pytest.mark.req("CHK-8")
def test_checkout_preserves_unrelated_products_orders_and_customers(client, db_path):
    set_cart(db_path, 1, [(2, 1)])
    before = snapshot(db_path)
    response = client.post("/checkout", headers=auth(1), json={})
    assert response.status_code == 201
    after = snapshot(db_path)
    before_products = {row[0]: row for row in before["products"]}
    after_products = {row[0]: row for row in after["products"]}
    for product_id in (1, 3, 4, 5, 6):
        assert after_products[product_id] == before_products[product_id]
    assert after["orders"][: len(before["orders"])] == before["orders"]
    assert after["order_items"][: len(before["order_items"])] == before["order_items"]
    assert after["users"] == before["users"]
    assert after["sessions"] == before["sessions"]
    assert after["carts"] == before["carts"]
