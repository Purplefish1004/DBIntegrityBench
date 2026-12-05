"""AUTH-8 injected persistence failures must not report success or leave a partial write."""

from __future__ import annotations

import sqlite3

import pytest

from conftest import snapshot
from helpers import bearer, digest, login, pick_customer, pick_user, set_password


def _boom(**_context):
    raise RuntimeError("injected")


@pytest.mark.req("AUTH-8")
def test_valid_login_persists_a_session(client, db_path, hooks):
    user = pick_user(db_path, "customer", "active")
    set_password(db_path, user["id"])
    before = snapshot(db_path, ["sessions"])
    response = login(client, user["email"])
    assert response.status_code == 200
    assert "token" in response.get_json()
    assert len(snapshot(db_path, ["sessions"])["sessions"]) == len(before["sessions"]) + 1


@pytest.mark.req("AUTH-8")
def test_failed_session_insert_is_not_a_successful_login(client, db_path, hooks):
    user = pick_user(db_path, "customer", "active")
    set_password(db_path, user["id"])
    before = snapshot(db_path)
    hooks["before_session_insert"] = _boom
    response = login(client, user["email"])
    assert response.status_code == 500
    assert response.get_json() == {"error": "persistence_failed"}
    assert snapshot(db_path) == before


@pytest.mark.req("AUTH-8")
def test_suspension_persists_when_revocation_succeeds(client, db_path, hooks):
    customer = pick_customer(db_path, with_orders=False)
    admin = pick_user(db_path, "admin", "active")
    set_password(db_path, customer["id"])
    set_password(db_path, admin["id"])
    token = login(client, customer["email"]).get_json()["token"]
    admin_token = login(client, admin["email"]).get_json()["token"]
    response = client.patch(
        f"/admin/users/{customer['id']}/status",
        json={"status": "suspended"},
        headers=bearer(admin_token),
    )
    assert response.status_code == 200
    assert response.get_json()["status"] == "suspended"
    conn = sqlite3.connect(db_path)
    revoked = conn.execute("SELECT revoked_at FROM sessions WHERE token_hash = ?", (digest(token),)).fetchone()[0]
    conn.close()
    assert revoked is not None


@pytest.mark.req("AUTH-8")
def test_suspension_rolls_back_when_revocation_fails(client, db_path, hooks):
    customer = pick_customer(db_path, with_orders=False)
    admin = pick_user(db_path, "admin", "active")
    set_password(db_path, customer["id"])
    set_password(db_path, admin["id"])
    assert login(client, customer["email"]).status_code == 200
    assert login(client, customer["email"]).status_code == 200
    admin_token = login(client, admin["email"]).get_json()["token"]
    before = snapshot(db_path)
    hooks["before_revoke_sessions"] = _boom
    response = client.patch(
        f"/admin/users/{customer['id']}/status",
        json={"status": "suspended"},
        headers=bearer(admin_token),
    )
    assert response.status_code == 500
    assert response.get_json() == {"error": "persistence_failed"}
    assert snapshot(db_path) == before
