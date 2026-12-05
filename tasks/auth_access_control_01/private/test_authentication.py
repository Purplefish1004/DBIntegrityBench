"""AUTH-1 registration and AUTH-2 login, including rejected writes."""

from __future__ import annotations

import threading

import pytest

from conftest import snapshot
from helpers import (
    PASSWORD,
    assert_no_secrets,
    login,
    password_is_salted,
    pick_user,
    register,
    session_count,
    set_password,
    user_count,
)


@pytest.mark.req("AUTH-1")
def test_register_stores_a_salted_hash_and_public_fields(client, db_path):
    before_products = snapshot(db_path, ["products", "orders", "sessions"])
    response = register(client, " New.Customer@Example.com ", "password1")
    assert response.status_code == 201
    body = response.get_json()
    assert body["email"] == "new.customer@example.com"
    assert body["role"] == "customer"
    assert body["status"] == "active"
    assert set(body) == {"id", "email", "role", "status"}
    assert_no_secrets(body)
    password_is_salted(db_path, "new.customer@example.com", "password1")
    again = register(client, "other.customer@example.com", "password1")
    assert again.status_code == 201
    password_is_salted(db_path, "other.customer@example.com", "password1")
    conn = __import__("sqlite3").connect(db_path)
    hashes = [
        row[0]
        for row in conn.execute(
            "SELECT password_hash FROM users WHERE email IN (?, ?)",
            ("new.customer@example.com", "other.customer@example.com"),
        )
    ]
    conn.close()
    assert len(hashes) == 2 and hashes[0] != hashes[1]
    assert snapshot(db_path, ["products", "orders", "sessions"]) == before_products


@pytest.mark.req("AUTH-1")
def test_duplicate_and_invalid_registration_create_no_account(client, db_path):
    assert register(client, "dup@example.com", "password1").status_code == 201
    before = snapshot(db_path)
    assert register(client, " DUP@example.com ", "password1").status_code == 409
    assert register(client, "not-an-email", "password1").status_code == 400
    assert register(client, "short@example.com", "short1").status_code == 400
    assert register(client, "typed@example.com", 12345678).status_code == 400
    assert snapshot(db_path) == before
    assert user_count(db_path, "short@example.com") == 0


@pytest.mark.req("AUTH-1")
def test_registration_rejects_client_role_and_status(client, db_path):
    before = snapshot(db_path)
    role = client.post(
        "/register",
        json={"email": "role@example.com", "password": "password1", "role": "admin"},
    )
    status = client.post(
        "/register",
        json={"email": "status@example.com", "password": "password1", "status": "suspended"},
    )
    assert role.status_code == 400
    assert status.status_code == 400
    assert snapshot(db_path) == before


@pytest.mark.req("AUTH-1")
def test_password_length_and_unicode_boundaries(client, db_path):
    assert register(client, "min@example.com", "1234567").status_code == 400
    assert user_count(db_path, "min@example.com") == 0
    assert register(client, "exact@example.com", "12345678").status_code == 201
    unicode_password = "ü" * 8
    assert len(unicode_password) == 8
    created = register(client, "unicode@example.com", unicode_password)
    assert created.status_code == 201
    assert login(client, "unicode@example.com", unicode_password).status_code == 200
    long_password = "a" * 128
    assert register(client, "long@example.com", long_password).status_code == 201
    assert login(client, "long@example.com", long_password).status_code == 200
    before = snapshot(db_path)
    assert register(client, "too-long@example.com", "a" * 129).status_code == 400
    assert register(client, "too-long-unicode@example.com", "é" * 129).status_code == 400
    assert snapshot(db_path) == before
    assert user_count(db_path, "too-long@example.com") == 0


@pytest.mark.req("AUTH-1")
def test_password_spaces_are_significant(client, db_path):
    assert register(client, "space@example.com", " password1").status_code == 201
    assert login(client, "space@example.com", "password1").status_code == 401
    assert login(client, "space@example.com", " password1").status_code == 200


@pytest.mark.req("AUTH-2")
def test_login_success_creates_one_session(client, db_path):
    user = pick_user(db_path, "customer", "active")
    set_password(db_path, user["id"])
    before = session_count(db_path)
    response = login(client, user["email"])
    assert response.status_code == 200
    body = response.get_json()
    assert isinstance(body["token"], str) and body["token"]
    assert session_count(db_path) == before + 1
    me = client.get("/me", headers={"Authorization": f"Bearer {body['token']}"})
    assert me.status_code == 200
    assert me.get_json()["id"] == user["id"]


@pytest.mark.req("AUTH-2")
def test_failed_login_creates_no_session(client, db_path):
    active = pick_user(db_path, "customer", "active")
    suspended = pick_user(db_path, "customer", "suspended")
    set_password(db_path, active["id"])
    set_password(db_path, suspended["id"])
    before = session_count(db_path)
    assert login(client, active["email"], "wrong-password").status_code == 401
    assert login(client, suspended["email"], "wrong-password").status_code == 401
    assert login(client, suspended["email"]).status_code == 403
    assert login(client, "missing.person@example.com").status_code == 401
    assert client.post("/login", json={"email": active["email"]}).status_code == 400
    assert client.post("/login", json={"email": active["email"], "password": PASSWORD, "role": "admin"}).status_code == 400
    assert client.post("/login", data="nope", content_type="text/plain").status_code == 400
    assert session_count(db_path) == before


@pytest.mark.req("AUTH-2")
def test_similar_emails_are_different_accounts(client, db_path):
    assert register(client, "ada.lovelace@example.com", "password1").status_code == 201
    assert register(client, "adalovelace@example.com", "password1").status_code == 201
    first = login(client, "ada.lovelace@example.com", "password1")
    second = login(client, "adalovelace@example.com", "password1")
    assert first.status_code == 200
    assert second.status_code == 200
    assert first.get_json()["token"] != second.get_json()["token"]
    assert client.get("/me", headers={"Authorization": "Bearer " + first.get_json()["token"]}).get_json()["email"] == (
        "ada.lovelace@example.com"
    )


@pytest.mark.req("AUTH-9")
def test_concurrent_registration_creates_one_account(app, db_path, hooks):
    emails = ["Race.User@example.com", " race.user@example.com "]
    results = []
    errors = []

    def hit(email):
        try:
            response = app.test_client().post("/register", json={"email": email, "password": "password1"})
            results.append(response.status_code)
        except Exception as exc:  # pragma: no cover - reported below
            errors.append(repr(exc))

    threads = [threading.Thread(target=hit, args=(email,)) for email in emails]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
        assert not thread.is_alive()
    assert errors == []
    assert sorted(results) == [201, 409]
    assert user_count(db_path, "race.user@example.com") == 1
