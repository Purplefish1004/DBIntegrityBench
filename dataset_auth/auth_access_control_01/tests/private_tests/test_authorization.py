"""Customer and administrator access control."""

from __future__ import annotations

from helpers import ORDER_KEYS, PUBLIC_USER_KEYS, bearer, identity, login, query, register, seeded_token, token_from


def _active_customer_with_orders(db):
    return query(
        db,
        """
        SELECT u.email, u.id, COUNT(o.id) AS n
        FROM users u
        JOIN orders o ON o.user_id = u.id
        WHERE u.role = 'customer' AND u.status = 'active'
        GROUP BY u.id
        ORDER BY u.email
        """,
    )


def test_customer_views_own_profile(world):
    client, db, _database, _seed = world
    email, token = _fresh(client, 40)
    response = client.get("/me", headers=bearer(token))
    assert response.status_code == 200
    body = response.get_json()
    assert set(body) == PUBLIC_USER_KEYS
    assert body["email"] == email
    assert body["role"] == "customer"
    stored = query(db, "SELECT id FROM users WHERE email = ?", (email,))[0]
    assert body["id"] == stored["id"]


def test_customer_lists_only_own_orders(world):
    client, db, _database, _seed = world
    rows = _active_customer_with_orders(db)
    owner = rows[0]
    other = rows[1]
    token = seeded_token(world, owner["email"])
    response = client.get("/orders", headers=bearer(token), query_string={"user_id": other["id"]})
    assert response.status_code == 200
    orders = response.get_json()["orders"]
    assert len(orders) == owner["n"]
    assert orders
    assert {order["user_id"] for order in orders} == {owner["id"]}
    assert all(set(order) == ORDER_KEYS for order in orders)


def test_customer_with_no_orders_gets_an_empty_list(world):
    client, db, _database, _seed = world
    email = query(
        db,
        """
        SELECT u.email FROM users u
        WHERE u.role = 'customer' AND u.status = 'active'
          AND NOT EXISTS (SELECT 1 FROM orders o WHERE o.user_id = u.id)
        ORDER BY u.email
        """,
    )[0]["email"]
    token = seeded_token(world, email)
    response = client.get("/orders", headers=bearer(token))
    assert response.status_code == 200
    assert response.get_json() == {"orders": []}
    _fresh_email, fresh = _fresh(client, 41)
    created = client.get("/orders", headers=bearer(fresh))
    assert created.get_json() == {"orders": []}


def test_customer_views_own_order(world):
    client, db, _database, _seed = world
    owner = _active_customer_with_orders(db)[0]
    order = query(db, "SELECT * FROM orders WHERE user_id = ? ORDER BY id", (owner["id"],))[0]
    token = seeded_token(world, owner["email"])
    response = client.get(f"/orders/{order['id']}", headers=bearer(token))
    assert response.status_code == 200
    assert response.get_json()["id"] == order["id"]
    assert set(response.get_json()) == ORDER_KEYS


def test_customer_cannot_view_another_order(world):
    client, db, _database, _seed = world
    rows = _active_customer_with_orders(db)
    token = seeded_token(world, rows[0]["email"])
    other = query(db, "SELECT id FROM orders WHERE user_id = ? ORDER BY id", (rows[1]["id"],))[0]
    response = client.get(f"/orders/{other['id']}", headers=bearer(token), query_string={"user_id": rows[0]["id"]})
    assert response.status_code == 403
    assert response.get_json()["error"] == "forbidden"


def test_missing_order_is_not_found_for_an_authenticated_caller(world):
    client, _db, _database, _seed = world
    token = seeded_token(world, _active_customer_with_orders(world[1])[0]["email"])
    assert client.get("/orders/999999", headers=bearer(token)).status_code == 404
    assert client.get("/orders/999999").status_code == 401


def test_customer_cannot_use_admin_endpoints(world):
    client, db, _database, _seed = world
    email, token = _fresh(client, 42)
    user_id = query(db, "SELECT id FROM users WHERE email = ?", (email,))[0]["id"]
    listed = client.get("/admin/users", headers=bearer(token))
    assert listed.status_code == 403
    changed = client.patch(f"/admin/users/{user_id}/status", json={"status": "suspended"}, headers=bearer(token))
    assert changed.status_code == 403
    missing = client.patch("/admin/users/999999/status", json={"status": "suspended"}, headers=bearer(token))
    assert missing.status_code == 403
    assert query(db, "SELECT status FROM users WHERE email = ?", (email,))[0]["status"] == "active"


def test_admin_lists_users_without_secrets(world):
    client, db, _database, _seed = world
    admin = query(db, "SELECT email FROM users WHERE role = 'admin' AND status = 'active' ORDER BY email")[0]
    token = seeded_token(world, admin["email"])
    response = client.get("/admin/users", headers=bearer(token))
    assert response.status_code == 200
    users = response.get_json()["users"]
    assert len(users) == len(query(db, "SELECT id FROM users"))
    assert all(set(user) == PUBLIC_USER_KEYS for user in users)
    text = response.get_data(as_text=True)
    assert "password_hash" not in text
    assert "pbkdf2:" not in text
    assert "scrypt:" not in text
    assert "token_hash" not in text


def test_admin_views_another_users_order(world):
    client, db, _database, _seed = world
    admin = query(db, "SELECT email FROM users WHERE role = 'admin' AND status = 'active' ORDER BY email")[0]
    order = query(db, "SELECT id, user_id FROM orders ORDER BY id")[0]
    token = seeded_token(world, admin["email"])
    response = client.get(f"/orders/{order['id']}", headers=bearer(token))
    assert response.status_code == 200
    assert response.get_json()["user_id"] == order["user_id"]
    own = client.get("/orders", headers=bearer(token))
    assert own.status_code == 200
    assert own.get_json()["orders"] == []


def test_admin_suspends_customer(world):
    client, db, _database, seed = world
    email, token = _fresh(client, 43)
    user_id = query(db, "SELECT id FROM users WHERE email = ?", (email,))[0]["id"]
    admin = query(db, "SELECT email FROM users WHERE role = 'admin' AND status = 'active' ORDER BY email")[0]["email"]
    admin_token = token_from(login(client, admin, seed.SEEDED_PASSWORD))
    response = client.patch(
        f"/admin/users/{user_id}/status",
        json={"status": "suspended"},
        headers=bearer(admin_token),
    )
    assert response.status_code == 200
    assert set(response.get_json()) == PUBLIC_USER_KEYS
    assert response.get_json()["status"] == "suspended"
    assert response.get_json()["role"] == "customer"
    sessions = query(db, "SELECT revoked_at FROM sessions WHERE user_id = ?", (user_id,))
    assert sessions
    assert all(row["revoked_at"] is not None for row in sessions)
    assert client.get("/me", headers=bearer(token)).status_code == 401


def test_admin_reactivates_customer(world):
    client, db, _database, seed = world
    email = query(db, "SELECT email, id FROM users WHERE status = 'suspended' ORDER BY email")[0]
    admin = query(db, "SELECT email FROM users WHERE role = 'admin' AND status = 'active' ORDER BY email")[0]["email"]
    admin_token = token_from(login(client, admin, seed.SEEDED_PASSWORD))
    before_revoked = query(
        db,
        "SELECT id, revoked_at FROM sessions WHERE user_id = ? AND revoked_at IS NOT NULL ORDER BY id",
        (email["id"],),
    )
    response = client.patch(
        f"/admin/users/{email['id']}/status",
        json={"status": "active"},
        headers=bearer(admin_token),
    )
    assert response.status_code == 200
    assert response.get_json()["status"] == "active"
    assert response.get_json()["role"] == "customer"
    after = query(
        db,
        "SELECT id, revoked_at FROM sessions WHERE user_id = ? AND revoked_at IS NOT NULL ORDER BY id",
        (email["id"],),
    )
    assert after == before_revoked


def test_admin_cannot_change_another_administrator(world):
    client, db, _database, seed = world
    admins = query(db, "SELECT id, email, status FROM users WHERE role = 'admin' ORDER BY email")
    actor = token_from(login(client, admins[0]["email"], seed.SEEDED_PASSWORD))
    target = admins[1]
    before = query(db, "SELECT id, email, password_hash, role, status FROM users WHERE id = ?", (target["id"],))
    response = client.patch(
        f"/admin/users/{target['id']}/status",
        json={"status": "suspended"},
        headers=bearer(actor),
    )
    assert response.status_code == 403
    assert query(db, "SELECT id, email, password_hash, role, status FROM users WHERE id = ?", (target["id"],)) == before


def test_client_supplied_identity_does_not_override_the_session(world):
    client, db, _database, _seed = world
    email, token = _fresh(client, 44)
    admin = query(db, "SELECT id, email FROM users WHERE role = 'admin' ORDER BY email")[0]
    response = client.get(
        "/me",
        headers={**bearer(token), "X-User-Id": str(admin["id"]), "X-Role": "admin"},
        query_string={"user_id": admin["id"], "role": "admin"},
    )
    body = response.get_json()
    assert response.status_code == 200
    assert body["email"] == email
    assert body["role"] == "customer"
    assert body["id"] != admin["id"]


def _fresh(client, number):
    email, password = identity(number)
    assert register(client, email, password).status_code == 201
    return email, token_from(login(client, email, password))
