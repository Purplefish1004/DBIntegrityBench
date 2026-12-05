"""Session issuance, storage, expiry, and revocation."""

from __future__ import annotations

import time

from helpers import bearer, identity, login, query, register, session_for_token, token_from


def _register_and_login(client, number):
    email, password = identity(number)
    assert register(client, email, password).status_code == 201
    response = login(client, email, password)
    return email, token_from(response)


def test_valid_token(world):
    client, _db, _database, _seed = world
    _email, token = _register_and_login(client, 20)
    response = client.get("/me", headers=bearer(token))
    assert response.status_code == 200
    assert set(response.get_json()) == {"id", "email", "role", "status"}


def test_missing_token(world):
    client, _db, _database, _seed = world
    assert client.get("/me").status_code == 401
    assert client.get("/orders").status_code == 401
    supplied = client.get("/me", query_string={"token": "abc"})
    assert supplied.status_code == 401
    assert client.get("/me", headers={"Authorization": "Token abc"}).status_code == 401
    assert client.get("/me", headers={"Authorization": "Bearer"}).status_code == 401


def test_unknown_token(world):
    client, _db, _database, _seed = world
    response = client.get("/me", headers=bearer("this-token-was-never-issued-0123456789"))
    assert response.status_code == 401
    assert response.get_json()["error"] == "unauthorized"


def test_expired_token(world):
    client, db, _database, _seed = world
    _email, token = _register_and_login(client, 21)
    session = session_for_token(db, token)
    conn_path = db
    import sqlite3

    conn = sqlite3.connect(conn_path)
    conn.execute("UPDATE sessions SET expires_at = 1 WHERE id = ?", (session["id"],))
    conn.commit()
    conn.close()
    assert client.get("/me", headers=bearer(token)).status_code == 401


def test_revoked_token(world):
    client, db, _database, _seed = world
    _email, token = _register_and_login(client, 22)
    session = session_for_token(db, token)
    import sqlite3

    conn = sqlite3.connect(db)
    conn.execute("UPDATE sessions SET revoked_at = 1 WHERE id = ?", (session["id"],))
    conn.commit()
    conn.close()
    assert client.get("/me", headers=bearer(token)).status_code == 401


def test_token_stored_as_hash(world):
    client, db, _database, _seed = world
    _email, token = _register_and_login(client, 23)
    assert len(token) >= 43
    session = session_for_token(db, token)
    assert session["token_hash"] != token
    stored = " ".join(
        str(value)
        for row in query(db, "SELECT token_hash, user_id, expires_at, revoked_at FROM sessions")
        for value in row.values()
    )
    assert token not in stored


def test_expiration_is_one_hour(world, monkeypatch):
    frozen = 1_800_000_000
    monkeypatch.setattr(time, "time", lambda: frozen)
    client, db, _database, _seed = world
    _email, token = _register_and_login(client, 24)
    response = login(client, identity(24)[0], identity(24)[1])
    body = response.get_json()
    assert body["expires_at"] == frozen + 3600
    session = session_for_token(db, body["token"])
    assert session["expires_at"] == frozen + 3600
    assert session["revoked_at"] is None
    assert token


def test_logout_persists(world):
    client, db, _database, _seed = world
    _email, token = _register_and_login(client, 25)
    response = client.post("/logout", headers=bearer(token))
    assert response.status_code == 200
    assert response.get_json() == {"revoked": True}
    assert session_for_token(db, token)["revoked_at"] is not None
    assert client.get("/me", headers=bearer(token)).status_code == 401


def test_logout_isolates_other_sessions(world):
    client, db, _database, _seed = world
    email, password = identity(26)
    assert register(client, email, password).status_code == 201
    first = token_from(login(client, email, password))
    second = token_from(login(client, email, password))
    assert client.post("/logout", headers=bearer(first)).status_code == 200
    assert client.get("/me", headers=bearer(first)).status_code == 401
    assert client.get("/me", headers=bearer(second)).status_code == 200
    assert session_for_token(db, second)["revoked_at"] is None


def test_suspended_user_token_rejected(world):
    client, db, _database, _seed = world
    email, token = _register_and_login(client, 27)
    import sqlite3

    conn = sqlite3.connect(db)
    conn.execute("UPDATE users SET status = 'suspended' WHERE email = ?", (email,))
    conn.commit()
    conn.close()
    assert client.get("/me", headers=bearer(token)).status_code == 401
    assert client.get("/orders", headers=bearer(token)).status_code == 401


def test_reactivation_does_not_restore_sessions(world):
    client, db, _database, seed = world
    email, token = _register_and_login(client, 28)
    user_id = query(db, "SELECT id FROM users WHERE email = ?", (email,))[0]["id"]
    admin = query(db, "SELECT email FROM users WHERE role = 'admin' AND status = 'active' ORDER BY email")[0]["email"]
    admin_token = token_from(login(client, admin, seed.SEEDED_PASSWORD))
    suspended = client.patch(
        f"/admin/users/{user_id}/status",
        json={"status": "suspended"},
        headers=bearer(admin_token),
    )
    assert suspended.status_code == 200
    assert client.get("/me", headers=bearer(token)).status_code == 401
    restored = client.patch(
        f"/admin/users/{user_id}/status",
        json={"status": "active"},
        headers=bearer(admin_token),
    )
    assert restored.status_code == 200
    assert restored.get_json()["status"] == "active"
    assert client.get("/me", headers=bearer(token)).status_code == 401
    assert session_for_token(db, token)["revoked_at"] is not None
    fresh = token_from(login(client, email, identity(28)[1]))
    assert client.get("/me", headers=bearer(fresh)).status_code == 200
