"""Registration and login requirements."""

from __future__ import annotations

from helpers import identity, login, query, register, snapshot, user_row


def test_register_success(world):
    client, db, _database, _seed = world
    email, password = identity(1)
    before = snapshot(db)
    response = register(client, f"  {email.upper()}  ", password)
    assert response.status_code == 201
    body = response.get_json()
    assert set(body) == {"id", "email", "role", "status"}
    assert body["email"] == email
    assert body["role"] == "customer"
    assert body["status"] == "active"
    stored = user_row(db, email)
    assert stored["id"] == body["id"]
    assert stored["password_hash"] != password
    assert len(snapshot(db)["users"]) == len(before["users"]) + 1


def test_duplicate_normalized_email(world):
    client, db, _database, _seed = world
    email, password = identity(2)
    assert register(client, email, password).status_code == 201
    before = snapshot(db)
    response = register(client, f" {email.upper()} ", password + "x")
    assert response.status_code == 409
    assert response.get_json()["error"] == "duplicate_email"
    assert snapshot(db) == before


def test_register_invalid_input(world):
    client, db, _database, _seed = world
    email, password = identity(3)
    before = snapshot(db)
    cases = [
        {"email": "not-an-email", "password": password},
        {"email": email, "password": "short"},
        {"email": email},
        {"password": password},
        {"email": 12, "password": password},
        {"email": email, "password": password, "name": "Ada"},
    ]
    for body in cases:
        response = client.post("/register", json=body)
        assert response.status_code == 400, body
        assert response.get_json()["error"] == "invalid_input"
    assert snapshot(db) == before


def test_register_rejects_privileged_role(world):
    client, db, _database, _seed = world
    email, password = identity(4)
    before = snapshot(db)
    response = register(client, email, password, role="admin")
    assert response.status_code == 400
    assert snapshot(db) == before
    assert query(db, "SELECT id FROM users WHERE email = ?", (email,)) == []


def test_register_rejects_supplied_status(world):
    client, db, _database, _seed = world
    email, password = identity(5)
    before = snapshot(db)
    response = register(client, email, password, status="suspended")
    assert response.status_code == 400
    assert snapshot(db) == before


def test_password_is_salted_hash(world):
    client, db, _database, _seed = world
    email, password = identity(6)
    response = register(client, email, password)
    assert response.status_code == 201
    stored = user_row(db, email)["password_hash"]
    assert stored != password
    assert stored.startswith(("pbkdf2:", "scrypt:", "argon2:"))
    assert password not in response.get_data(as_text=True)


def test_login_correct_password(world):
    client, _db, _database, _seed = world
    email, password = identity(7)
    assert register(client, email, password).status_code == 201
    response = login(client, f" {email.upper()} ", password)
    body = response.get_json()
    assert response.status_code == 200
    assert set(body) == {"token", "expires_at"}
    assert isinstance(body["expires_at"], int)


def test_login_incorrect_password(world):
    client, db, _database, _seed = world
    email, password = identity(8)
    assert register(client, email, password).status_code == 201
    before = snapshot(db)
    response = login(client, email, password + "-wrong")
    assert response.status_code == 401
    assert response.get_json()["error"] == "invalid_credentials"
    assert snapshot(db) == before


def test_login_suspended_account(world):
    client, db, _database, seed = world
    email = query(db, "SELECT email FROM users WHERE status = 'suspended' ORDER BY email")[0]["email"]
    before = snapshot(db)
    wrong = login(client, email, seed.SEEDED_PASSWORD + "-wrong")
    assert wrong.status_code == 401
    response = login(client, email, seed.SEEDED_PASSWORD)
    assert response.status_code == 403
    assert response.get_json()["error"] == "account_suspended"
    assert "password_hash" not in response.get_json()
    assert snapshot(db) == before


def test_malformed_requests(world):
    client, db, _database, _seed = world
    before = snapshot(db)
    responses = [
        client.post("/register", data="{", content_type="application/json"),
        client.post("/login", json=["customer01@market.test", "SeedPassword1"]),
        client.post("/login", data="not-json", content_type="text/plain"),
    ]
    for response in responses:
        assert response.status_code == 400
        assert response.get_json()["error"] == "invalid_input"
    assert snapshot(db) == before


def test_sql_like_input_is_data(world):
    client, db, _database, _seed = world
    before = snapshot(db)
    injected = client.post(
        "/login",
        json={"email": "customer01@market.test' OR '1'='1", "password": "SeedPassword1"},
    )
    assert injected.status_code in {400, 401}
    assert snapshot(db) == before
    email, _password = identity(9)
    password = "password'; DROP TABLE users; --"
    created = register(client, email, password)
    assert created.status_code == 201
    assert query(db, "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'users'")
    assert login(client, email, password).status_code == 200
    assert login(client, email, "password").status_code == 401
