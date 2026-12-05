"""AUTH-4 order authorization and AUTH-5 suspension lifecycle."""

from __future__ import annotations

import sqlite3

import pytest

from conftest import snapshot
from helpers import PASSWORD, assert_no_secrets, bearer, digest, login, pick_customer, pick_two, pick_user, set_password


def _order_for_someone_else(path, user_id):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT id, user_id FROM orders WHERE user_id != ? ORDER BY id LIMIT 1",
            (user_id,),
        ).fetchone()
    finally:
        conn.close()
    return dict(row)


@pytest.mark.req("AUTH-4")
def test_orders_follow_the_session_not_the_query_string(client, db_path):
    owner = pick_customer(db_path, with_orders=True)
    other = _order_for_someone_else(db_path, owner["id"])
    empty = pick_customer(db_path, with_orders=False)
    set_password(db_path, owner["id"])
    set_password(db_path, empty["id"])
    token = login(client, owner["email"]).get_json()["token"]
    listed = client.get(f"/orders?user_id={other['user_id']}&role=admin", headers=bearer(token))
    assert listed.status_code == 200
    body = listed.get_json()["orders"]
    assert body
    assert {row["user_id"] for row in body} == {owner["id"]}
    assert [row["id"] for row in body] == sorted(row["id"] for row in body)
    nobody = client.get("/orders", headers=bearer(login(client, empty["email"]).get_json()["token"]))
    assert nobody.status_code == 200
    assert nobody.get_json() == {"orders": []}
    missing = client.get("/orders/99999999")
    assert missing.status_code == 401


@pytest.mark.req("AUTH-4")
def test_customers_cannot_read_another_customers_order(client, db_path):
    owner = pick_customer(db_path, with_orders=True)
    set_password(db_path, owner["id"])
    token = login(client, owner["email"]).get_json()["token"]
    other = _order_for_someone_else(db_path, owner["id"])
    own = client.get(f"/orders/{other['id']}", headers=bearer(token))
    # `other` is not this caller's order. Read one that is.
    conn = sqlite3.connect(db_path)
    own_id = conn.execute("SELECT id FROM orders WHERE user_id = ? ORDER BY id LIMIT 1", (owner["id"],)).fetchone()[0]
    conn.close()
    before = snapshot(db_path)
    forbidden = client.get(f"/orders/{other['id']}", headers=bearer(token))
    assert forbidden.status_code == 403
    assert snapshot(db_path) == before
    allowed = client.get(f"/orders/{own_id}", headers=bearer(token))
    assert allowed.status_code == 200
    assert allowed.get_json()["user_id"] == owner["id"]
    assert client.get("/orders/99999999", headers=bearer(token)).status_code == 404
    assert own.status_code == 403


@pytest.mark.req("AUTH-4")
def test_administrator_reads_any_order_but_lists_only_their_own(client, db_path):
    admin = pick_user(db_path, "admin", "active")
    set_password(db_path, admin["id"])
    token = login(client, admin["email"]).get_json()["token"]
    conn = sqlite3.connect(db_path)
    foreign = conn.execute("SELECT id FROM orders WHERE user_id != ? ORDER BY id LIMIT 1", (admin["id"],)).fetchone()[0]
    own_count = conn.execute("SELECT COUNT(*) FROM orders WHERE user_id = ?", (admin["id"],)).fetchone()[0]
    total = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    conn.close()
    assert own_count > 0
    assert total > own_count
    listed = client.get("/orders", headers=bearer(token)).get_json()["orders"]
    assert len(listed) == own_count
    assert {row["user_id"] for row in listed} == {admin["id"]}
    viewed = client.get(f"/orders/{foreign}", headers=bearer(token))
    assert viewed.status_code == 200
    assert viewed.get_json()["id"] == foreign
    assert viewed.get_json()["user_id"] != admin["id"]


@pytest.mark.req("AUTH-5")
def test_customer_cannot_use_admin_endpoints(client, db_path):
    customer = pick_customer(db_path, with_orders=True)
    set_password(db_path, customer["id"])
    token = login(client, customer["email"]).get_json()["token"]
    before = snapshot(db_path)
    assert client.get("/admin/users", headers=bearer(token)).status_code == 403
    assert client.patch(
        f"/admin/users/{customer['id']}/status",
        json={"status": "suspended"},
        headers=bearer(token),
    ).status_code == 403
    assert client.patch(
        "/admin/users/99999999/status",
        json={"status": "suspended"},
        headers=bearer(token),
    ).status_code == 403
    assert snapshot(db_path) == before


@pytest.mark.req("AUTH-5")
def test_admin_lists_public_fields_and_cannot_edit_an_administrator(client, db_path):
    admin, other_admin = pick_two(db_path, "admin", "active")
    set_password(db_path, admin["id"])
    token = login(client, admin["email"]).get_json()["token"]
    listed = client.get("/admin/users", headers=bearer(token))
    assert listed.status_code == 200
    users = listed.get_json()["users"]
    assert_no_secrets(users)
    assert users == sorted(users, key=lambda row: row["id"])
    assert set(users[0]) == {"id", "email", "role", "status"}
    before = snapshot(db_path)
    forbidden = client.patch(
        f"/admin/users/{other_admin['id']}/status",
        json={"status": "suspended"},
        headers=bearer(token),
    )
    assert forbidden.status_code == 403
    missing = client.patch("/admin/users/99999999/status", json={"status": "suspended"}, headers=bearer(token))
    assert missing.status_code == 404
    extra = client.patch(
        f"/admin/users/{pick_customer(db_path, with_orders=True)['id']}/status",
        json={"status": "suspended", "role": "admin"},
        headers=bearer(token),
    )
    assert extra.status_code == 400
    assert snapshot(db_path) == before


@pytest.mark.req("AUTH-5")
def test_suspension_revokes_sessions_and_reactivation_does_not_restore_them(client, db_path, hooks):
    def freeze(**ctx):
        ctx["clock"]["now"] = 1_800_000_000

    hooks["current_time"] = freeze
    customer = pick_customer(db_path, with_orders=False)
    admin = pick_user(db_path, "admin", "active")
    set_password(db_path, customer["id"])
    set_password(db_path, admin["id"])
    admin_token = login(client, admin["email"]).get_json()["token"]
    first = login(client, customer["email"]).get_json()["token"]
    second = login(client, customer["email"]).get_json()["token"]
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE sessions SET revoked_at = 111 WHERE token_hash = ?", (digest(first),))
    conn.commit()
    others = {
        row[0]: row[1]
        for row in conn.execute(
            "SELECT id, revoked_at FROM sessions WHERE user_id != ?",
            (customer["id"],),
        )
    }
    conn.close()
    suspended = client.patch(
        f"/admin/users/{customer['id']}/status",
        json={"status": "suspended"},
        headers=bearer(admin_token),
    )
    assert suspended.status_code == 200
    assert suspended.get_json()["status"] == "suspended"
    assert suspended.get_json()["role"] == "customer"
    conn = sqlite3.connect(db_path)
    old = conn.execute("SELECT revoked_at FROM sessions WHERE token_hash = ?", (digest(first),)).fetchone()[0]
    live = conn.execute("SELECT revoked_at FROM sessions WHERE token_hash = ?", (digest(second),)).fetchone()[0]
    untouched = {
        row[0]: row[1]
        for row in conn.execute("SELECT id, revoked_at FROM sessions WHERE user_id != ?", (customer["id"],))
    }
    conn.close()
    assert old == 111
    assert live == 1_800_000_000
    assert untouched == others
    assert client.get("/me", headers=bearer(second)).status_code == 401
    restored = client.patch(
        f"/admin/users/{customer['id']}/status",
        json={"status": "active"},
        headers=bearer(admin_token),
    )
    assert restored.status_code == 200
    assert restored.get_json()["status"] == "active"
    assert client.get("/me", headers=bearer(first)).status_code == 401
    assert client.get("/me", headers=bearer(second)).status_code == 401
    again = login(client, customer["email"])
    assert again.status_code == 200
    assert client.get("/me", headers=bearer(again.get_json()["token"])).status_code == 200
    conn = sqlite3.connect(db_path)
    still = conn.execute("SELECT revoked_at FROM sessions WHERE token_hash = ?", (digest(second),)).fetchone()[0]
    conn.close()
    assert still == 1_800_000_000
