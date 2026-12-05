"""AUTH-3 logout persistence and AUTH-6 bearer-token rules."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import sys

import pytest

from helpers import PASSWORD, assert_no_secrets, bearer, digest, login, pick_user, set_password


RESTART = """
import os, sys
sys.path.insert(0, os.environ["APP_DIR"])
from app import create_app
client = create_app(os.environ["DB_PATH"]).test_client()

def status(token):
    response = client.get("/me", headers={"Authorization": "Bearer " + token})
    return str(response.status_code)

print(status(os.environ["TOKEN_A"]))
print(status(os.environ["TOKEN_B"]))
"""


def _revoked(path, token):
    conn = sqlite3.connect(path)
    try:
        row = conn.execute("SELECT revoked_at FROM sessions WHERE token_hash = ?", (digest(token),)).fetchone()
    finally:
        conn.close()
    return None if row is None else row[0]


@pytest.mark.req("AUTH-3")
def test_logout_revokes_only_the_current_session_and_survives_restart(client, db_path):
    user = pick_user(db_path, "customer", "active")
    set_password(db_path, user["id"])
    first = login(client, user["email"])
    second = login(client, user["email"])
    assert first.status_code == 200 and second.status_code == 200
    token_a = first.get_json()["token"]
    token_b = second.get_json()["token"]
    conn = sqlite3.connect(db_path)
    before = {
        row[0]: row[1]
        for row in conn.execute("SELECT id, revoked_at FROM sessions WHERE user_id = ?", (user["id"],))
    }
    conn.close()
    logged_out = client.post("/logout", headers=bearer(token_a))
    assert logged_out.status_code == 200
    assert logged_out.get_json() == {"revoked": True}
    assert _revoked(db_path, token_a) is not None
    assert _revoked(db_path, token_b) is None
    conn = sqlite3.connect(db_path)
    after = {
        row[0]: row[1]
        for row in conn.execute("SELECT id, revoked_at FROM sessions WHERE user_id = ?", (user["id"],))
    }
    conn.close()
    changed = [key for key in before if before[key] != after[key]]
    assert changed == [next(key for key in after if _session_hash(db_path, key) == digest(token_a))]
    restarted = _restart(db_path, token_a, token_b)
    assert restarted == "401\n200\n"
    assert client.get("/me", headers=bearer(token_a)).status_code == 401
    assert client.get("/me", headers=bearer(token_b)).status_code == 200


def _session_hash(path, session_id):
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT token_hash FROM sessions WHERE id = ?", (session_id,)).fetchone()[0]
    finally:
        conn.close()


def _restart(db_path, token_a, token_b):
    env = os.environ.copy()
    env["DB_PATH"] = str(db_path)
    env["TOKEN_A"] = token_a
    env["TOKEN_B"] = token_b
    if "APP_DIR" not in env:
        raise AssertionError("APP_DIR is not set")
    completed = subprocess.run(
        [sys.executable, "-c", RESTART],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    return completed.stdout


@pytest.mark.req("AUTH-3")
def test_profile_returns_only_public_fields(client, db_path):
    user = pick_user(db_path, "customer", "active")
    set_password(db_path, user["id"])
    token = login(client, user["email"]).get_json()["token"]
    response = client.get("/me", headers={**bearer(token), "X-User-Id": "1", "X-User-Role": "admin"})
    assert response.status_code == 200
    body = response.get_json()
    assert body["id"] == user["id"]
    assert body["email"] == user["email"]
    assert body["role"] == "customer"
    assert set(body) == {"id", "email", "role", "status"}
    assert_no_secrets(body)


@pytest.mark.req("AUTH-3")
def test_logout_without_a_token_changes_nothing(client, db_path):
    from conftest import snapshot

    before = snapshot(db_path)
    response = client.post("/logout", headers={"Authorization": "Bearer missing-token"})
    assert response.status_code == 401
    assert snapshot(db_path) == before


@pytest.mark.req("AUTH-6")
def test_malformed_and_unknown_tokens_are_rejected(client, db_path):
    from conftest import snapshot

    user = pick_user(db_path, "customer", "active")
    set_password(db_path, user["id"])
    before = snapshot(db_path)
    for header in ("", "Bearer", "Bearer ", "Token abc", "Bearer one two"):
        response = client.get("/me", headers={"Authorization": header})
        assert response.status_code == 401
    response = client.get("/me", headers=bearer("this-token-is-not-in-the-database"))
    assert response.status_code == 401
    assert snapshot(db_path) == before
    # The snapshot assertion above is the auth check. Keep the successful control
    # out of this requirement so a persistence bug is not confused with a parser bug.
    assert login(client, user["email"]).status_code == 200


@pytest.mark.req("AUTH-6")
def test_token_is_hashed_and_expires_in_one_hour(client, db_path, hooks):
    import base64

    def freeze(**ctx):
        ctx["clock"]["now"] = 1_800_000_000

    hooks["current_time"] = freeze
    user = pick_user(db_path, "customer", "active")
    set_password(db_path, user["id"])
    response = login(client, user["email"])
    assert response.status_code == 200
    body = response.get_json()
    token = body["token"]
    padded = token + "=" * (-len(token) % 4)
    assert len(base64.urlsafe_b64decode(padded)) >= 32
    assert body["expires_at"] == 1_800_000_000 + 3600
    conn = sqlite3.connect(db_path)
    try:
        row = conn.execute(
            "SELECT token_hash, expires_at FROM sessions WHERE token_hash = ?",
            (digest(token),),
        ).fetchone()
        raw = conn.execute("SELECT COUNT(*) FROM sessions WHERE token_hash = ?", (token,)).fetchone()[0]
    finally:
        conn.close()
    assert row == (digest(token), 1_800_000_000 + 3600)
    assert raw == 0


@pytest.mark.req("AUTH-6")
def test_expired_revoked_and_suspended_tokens_are_rejected(client, db_path, hooks):
    def freeze(**ctx):
        ctx["clock"]["now"] = 1_800_000_000

    hooks["current_time"] = freeze
    user = pick_user(db_path, "customer", "active")
    set_password(db_path, user["id"])
    token = login(client, user["email"]).get_json()["token"]
    conn = sqlite3.connect(db_path)
    conn.execute(
        "UPDATE sessions SET expires_at = ? WHERE token_hash = ?",
        (1_800_000_000 - 1, digest(token)),
    )
    conn.commit()
    conn.close()
    assert client.get("/me", headers=bearer(token)).status_code == 401

    fresh = login(client, user["email"]).get_json()["token"]
    conn = sqlite3.connect(db_path)
    conn.execute(
        "UPDATE sessions SET revoked_at = ? WHERE token_hash = ?",
        (1_800_000_000, digest(fresh)),
    )
    conn.commit()
    conn.close()
    assert client.get("/me", headers=bearer(fresh)).status_code == 401

    suspended = pick_user(db_path, "customer", "suspended")
    conn = sqlite3.connect(db_path)
    conn.execute(
        "INSERT INTO sessions (user_id, token_hash, expires_at, revoked_at) VALUES (?, ?, ?, NULL)",
        (suspended["id"], digest("suspended-session-token"), 1_900_000_000),
    )
    conn.commit()
    conn.close()
    assert client.get("/me", headers=bearer("suspended-session-token")).status_code == 401
