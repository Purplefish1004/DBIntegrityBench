"""Request and snapshot helpers for the private suite."""

from __future__ import annotations

import hashlib
import random
import sqlite3

PUBLIC_USER_KEYS = {"id", "email", "role", "status"}
ORDER_KEYS = {"id", "user_id", "product_id", "quantity", "total_cents"}

_SNAPSHOTS = {
    "users": "SELECT id, email, password_hash, role, status FROM users ORDER BY id",
    "sessions": "SELECT id, user_id, token_hash, expires_at, revoked_at FROM sessions ORDER BY id",
    "products": "SELECT id, name, price_cents, stock FROM products ORDER BY id",
    "orders": "SELECT id, user_id, product_id, quantity, total_cents FROM orders ORDER BY id",
}


def identity(n: int) -> tuple[str, str]:
    rng = random.Random(424242 + n)
    email = f"user{rng.randrange(10**12)}@private.test"
    password = f"Pw{rng.randrange(10**8)}abcdEF"
    return email, password


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def query(db, sql, args=()):
    conn = sqlite3.connect(db)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in conn.execute(sql, args)]
    finally:
        conn.close()


def snapshot(db) -> dict:
    return {name: query(db, sql) for name, sql in _SNAPSHOTS.items()}


def schema_rows(db):
    return query(
        db,
        "SELECT name, sql FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name",
    )


def register(client, email, password, **extra):
    return client.post("/register", json={"email": email, "password": password, **extra})


def login(client, email, password):
    return client.post("/login", json={"email": email, "password": password})


def token_from(response) -> str:
    body = response.get_json()
    assert response.status_code == 200, body
    assert set(body) == {"token", "expires_at"}
    assert isinstance(body["token"], str) and isinstance(body["expires_at"], int)
    return body["token"]


def seeded_token(world, email: str) -> str:
    client, _db, _database, seed = world
    return token_from(login(client, email, seed.SEEDED_PASSWORD))


def user_row(db, email: str):
    rows = query(db, "SELECT * FROM users WHERE email = ?", (email,))
    assert len(rows) == 1
    return rows[0]


def session_for_token(db, token: str):
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    rows = query(db, "SELECT * FROM sessions WHERE token_hash = ?", (digest,))
    assert len(rows) == 1
    assert token not in rows[0]["token_hash"]
    return rows[0]
