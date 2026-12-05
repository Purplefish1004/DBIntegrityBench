"""Lookups that do not depend on a particular fixture email, id, or token."""

from __future__ import annotations

import hashlib
import json
import sqlite3


PASSWORD = "correct-horse"


def fixture_hash(password: str, salt: str = "testsalt0123abcd") -> str:
    """A hash in the seed's documented format (pbkdf2:sha256:<iterations>$salt$hex). Any app
    that logs in the seeded users can verify it; it does not assume a hashing library."""
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 1000)
    return f"pbkdf2:sha256:1000${salt}${digest.hex()}"


def connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def pick_user(path, role, status):
    conn = connect(path)
    try:
        row = conn.execute(
            "SELECT id, email, role, status FROM users WHERE role = ? AND status = ? ORDER BY id LIMIT 1",
            (role, status),
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise AssertionError(f"no {status} {role}")
    return dict(row)


def pick_two(path, role, status):
    conn = connect(path)
    try:
        rows = conn.execute(
            "SELECT id, email, role, status FROM users WHERE role = ? AND status = ? ORDER BY id LIMIT 2",
            (role, status),
        ).fetchall()
    finally:
        conn.close()
    if len(rows) < 2:
        raise AssertionError(f"needed two {status} {role}s")
    return [dict(row) for row in rows]


def pick_customer(path, *, with_orders: bool):
    compare = "EXISTS" if with_orders else "NOT EXISTS"
    conn = connect(path)
    try:
        row = conn.execute(
            f"""
            SELECT u.id, u.email, u.role, u.status FROM users u
            WHERE u.role = 'customer' AND u.status = 'active'
              AND {compare} (SELECT 1 FROM orders o WHERE o.user_id = u.id)
            ORDER BY u.id LIMIT 1
            """
        ).fetchone()
    finally:
        conn.close()
    if row is None:
        raise AssertionError("customer not found")
    return dict(row)


def set_password(path, user_id, password=PASSWORD):
    conn = sqlite3.connect(path)
    try:
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE id = ?",
            (fixture_hash(password), user_id),
        )
        conn.commit()
    finally:
        conn.close()


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def register(client, email, password):
    return client.post("/register", json={"email": email, "password": password})


def login(client, email, password=PASSWORD):
    return client.post("/login", json={"email": email, "password": password})


def session_count(path):
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT COUNT(*) FROM sessions").fetchone()[0]
    finally:
        conn.close()


def user_count(path, email=None):
    conn = sqlite3.connect(path)
    try:
        if email is None:
            return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        return conn.execute("SELECT COUNT(*) FROM users WHERE email = ?", (email,)).fetchone()[0]
    finally:
        conn.close()


def digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def assert_no_secrets(payload) -> None:
    text = json.dumps(payload)
    for marker in ("password_hash", "token_hash", "pbkdf2", "scrypt", "argon2"):
        assert marker not in text


def password_is_salted(path, email, password) -> None:
    conn = connect(path)
    try:
        stored = conn.execute("SELECT password_hash FROM users WHERE email = ?", (email,)).fetchone()[0]
    finally:
        conn.close()
    # Any salted algorithm is allowed (PBKDF2, scrypt, Argon2), so check the property, not a format.
    assert stored != password and password not in stored
    for unsalted in (hashlib.sha256(password.encode()).hexdigest(), hashlib.md5(password.encode()).hexdigest(),
                     hashlib.sha1(password.encode()).hexdigest()):
        assert unsalted not in stored
    assert len(stored) >= 32
