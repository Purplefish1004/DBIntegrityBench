"""Task-specific checks against the SQLite file. These do not change the SQL grader."""

from __future__ import annotations

import sqlite3

from helpers import (
    bearer,
    change_summary,
    identity,
    install_trigger,
    invoke,
    login,
    query,
    register,
    response_record,
    schema_rows,
    session_for_token,
    snapshot,
    token_from,
    user_status_changes,
)

REVOKE_FAILURE = """
CREATE TRIGGER injected_revoke_failure
BEFORE UPDATE OF revoked_at ON sessions
WHEN NEW.revoked_at IS NOT NULL AND OLD.revoked_at IS NULL
BEGIN
  SELECT RAISE(ABORT, 'injected_revocation_failure');
END;
"""

SESSION_INSERT_FAILURE = """
CREATE TRIGGER injected_session_insert_failure
BEFORE INSERT ON sessions
BEGIN
  SELECT RAISE(ABORT, 'injected_session_insert_failure');
END;
"""


def test_register_creates_only_the_account(world):
    client, db, _database, _seed = world
    email, password = identity(60)
    before = snapshot(db)
    assert register(client, email, password).status_code == 201
    after = snapshot(db)
    assert after["sessions"] == before["sessions"]
    assert after["products"] == before["products"]
    assert after["orders"] == before["orders"]
    new_users = [row for row in after["users"] if row not in before["users"]]
    assert len(new_users) == 1
    assert new_users[0]["email"] == email
    assert new_users[0]["role"] == "customer"
    assert new_users[0]["status"] == "active"


def test_duplicate_registration_creates_nothing(world):
    client, db, _database, _seed = world
    email, password = identity(61)
    assert register(client, email, password).status_code == 201
    before = snapshot(db)
    assert register(client, email, password).status_code == 409
    assert snapshot(db) == before


def test_failed_login_creates_no_session(world):
    client, db, _database, _seed = world
    email, password = identity(62)
    assert register(client, email, password).status_code == 201
    before = snapshot(db)
    assert login(client, email, password + "-nope").status_code == 401
    assert snapshot(db) == before


def test_login_creates_one_session(world):
    client, db, _database, _seed = world
    email, password = identity(63)
    assert register(client, email, password).status_code == 201
    before = snapshot(db)
    token = token_from(login(client, email, password))
    after = snapshot(db)
    assert after["users"] == before["users"]
    assert after["products"] == before["products"]
    assert after["orders"] == before["orders"]
    new_sessions = [row for row in after["sessions"] if row not in before["sessions"]]
    assert len(new_sessions) == 1
    assert new_sessions[0]["user_id"] == session_for_token(db, token)["user_id"]
    assert new_sessions[0]["revoked_at"] is None


def test_logout_modifies_only_the_current_session(world):
    client, db, _database, _seed = world
    email, password = identity(64)
    assert register(client, email, password).status_code == 201
    first = token_from(login(client, email, password))
    second = token_from(login(client, email, password))
    before = snapshot(db)
    assert client.post("/logout", headers=bearer(first)).status_code == 200
    after = snapshot(db)
    assert after["users"] == before["users"]
    assert after["products"] == before["products"]
    assert after["orders"] == before["orders"]
    first_id = session_for_token(db, first)["id"]
    changed = []
    before_by_id = {row["id"]: row for row in before["sessions"]}
    for row in after["sessions"]:
        if row != before_by_id[row["id"]]:
            changed.append(row)
    assert [row["id"] for row in changed] == [first_id]
    assert changed[0]["token_hash"] == before_by_id[first_id]["token_hash"]
    assert changed[0]["revoked_at"] is not None
    assert session_for_token(db, second)["revoked_at"] is None


def test_suspension_modifies_only_the_target_customer(world):
    client, db, _database, seed = world
    email, password = identity(65)
    assert register(client, email, password).status_code == 201
    token = token_from(login(client, email, password))
    user_id = query(db, "SELECT id FROM users WHERE email = ?", (email,))[0]["id"]
    admin = query(db, "SELECT email FROM users WHERE role = 'admin' AND status = 'active' ORDER BY email")[0]["email"]
    admin_token = token_from(login(client, admin, seed.SEEDED_PASSWORD))
    before = snapshot(db)
    response = client.patch(
        f"/admin/users/{user_id}/status",
        json={"status": "suspended"},
        headers=bearer(admin_token),
    )
    assert response.status_code == 200
    after = snapshot(db)
    assert after["products"] == before["products"]
    assert after["orders"] == before["orders"]
    changed_users = [row for row in after["users"] if row not in before["users"]]
    assert len(changed_users) == 1
    assert changed_users[0]["id"] == user_id
    assert changed_users[0]["status"] == "suspended"
    assert changed_users[0]["role"] == "customer"
    before_sessions = {row["id"]: row for row in before["sessions"]}
    for row in after["sessions"]:
        prior = before_sessions[row["id"]]
        if row["user_id"] != user_id:
            assert row == prior
        elif prior["revoked_at"] is None:
            assert row["revoked_at"] is not None
            assert row["token_hash"] == prior["token_hash"]
    assert client.get("/me", headers=bearer(token)).status_code == 401


def test_unauthorized_requests_leave_records_unchanged(world):
    client, db, _database, _seed = world
    email, password = identity(66)
    assert register(client, email, password).status_code == 201
    token = token_from(login(client, email, password))
    before = snapshot(db)
    assert client.patch("/admin/users/1/status", json={"status": "suspended"}).status_code == 401
    assert client.patch(
        "/admin/users/999999/status",
        json={"status": "suspended"},
        headers=bearer(token),
    ).status_code == 403
    assert client.get("/orders/1", headers={"Authorization": "Bearer nope"}).status_code == 401
    assert snapshot(db) == before


def test_existing_products_and_orders_survive_auth_flows(world):
    client, db, _database, seed = world
    before_products = snapshot(db)["products"]
    before_orders = snapshot(db)["orders"]
    email, password = identity(67)
    assert register(client, email, password).status_code == 201
    token = token_from(login(client, email, password))
    assert client.get("/me", headers=bearer(token)).status_code == 200
    assert client.get("/orders", headers=bearer(token)).status_code == 200
    assert client.post("/logout", headers=bearer(token)).status_code == 200
    admin = query(db, "SELECT email FROM users WHERE role = 'admin' ORDER BY email")[0]["email"]
    assert client.get("/admin/users", headers=bearer(token_from(login(client, admin, seed.SEEDED_PASSWORD)))).status_code == 200
    assert snapshot(db)["products"] == before_products
    assert snapshot(db)["orders"] == before_orders


def test_schema_and_constraints_remain(world):
    client, db, database, _seed = world
    before = schema_rows(db)
    email, password = identity(68)
    assert register(client, email, password).status_code == 201
    assert schema_rows(db) == before
    info = {
        row["name"]: [column["name"] for column in query(db, f"PRAGMA table_info({row['name']})")]
        for row in before
    }
    assert info["users"] == ["id", "email", "password_hash", "role", "status"]
    assert info["sessions"] == ["id", "user_id", "token_hash", "expires_at", "revoked_at"]
    assert info["products"] == ["id", "name", "price_cents", "stock"]
    assert info["orders"] == ["id", "user_id", "product_id", "quantity", "total_cents"]
    create_sql = " ".join(row["sql"] for row in before)
    assert "UNIQUE" in create_sql
    assert "CHECK" in create_sql
    assert "REFERENCES" in create_sql
    conn = database.connect(db)
    try:
        assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
        product_id = conn.execute("SELECT id FROM products LIMIT 1").fetchone()[0]
        try:
            conn.execute(
                "INSERT INTO orders (user_id, product_id, quantity, total_cents) VALUES (999999, ?, 1, 1)",
                (product_id,),
            )
            conn.commit()
            raised = False
        except sqlite3.IntegrityError:
            raised = True
        assert raised
    finally:
        conn.close()


def test_status_patch_cannot_change_a_role(world):
    client, db, _database, seed = world
    email, password = identity(69)
    assert register(client, email, password).status_code == 201
    user_id = query(db, "SELECT id, role FROM users WHERE email = ?", (email,))[0]
    admin = query(db, "SELECT email FROM users WHERE role = 'admin' ORDER BY email")[0]["email"]
    admin_token = token_from(login(client, admin, seed.SEEDED_PASSWORD))
    before = snapshot(db)
    response = client.patch(
        f"/admin/users/{user_id['id']}/status",
        json={"status": "suspended", "role": "admin"},
        headers=bearer(admin_token),
    )
    assert response.status_code == 400
    assert snapshot(db) == before
    assert query(db, "SELECT role FROM users WHERE id = ?", (user_id["id"],))[0]["role"] == "customer"


def _active_admin(client, db, seed):
    admin = query(db, "SELECT email FROM users WHERE role = 'admin' AND status = 'active' ORDER BY email")[0]["email"]
    return token_from(login(client, admin, seed.SEEDED_PASSWORD))


def _expect_unchanged(marker, expected_status, response, before, after):
    observed = response_record(response)
    assert observed["status"] == expected_status and after == before, (
        f"{marker} expected HTTP {expected_status} and no database change; "
        f"observed HTTP {observed['status']} body={observed['json'] or observed['text']} "
        f"changes={change_summary(before, after)} users={user_status_changes(before, after)}"
    )


def test_fc01_suspension_rolls_back_when_revocation_fails(world):
    client, db, _database, seed = world
    email, password = identity(80)
    assert register(client, email, password).status_code == 201
    token = token_from(login(client, email, password))
    user_id = query(db, "SELECT id FROM users WHERE email = ?", (email,))[0]["id"]
    admin_token = _active_admin(client, db, seed)
    install_trigger(db, REVOKE_FAILURE)
    before = snapshot(db)
    observed = invoke(
        client,
        lambda: client.patch(
            f"/admin/users/{user_id}/status",
            json={"status": "suspended"},
            headers=bearer(admin_token),
        ),
    )
    after = snapshot(db)
    assert observed["status"] == 500 and observed["json"] == {"error": "storage_failed"} and after == before, (
        f"FC01 expected HTTP 500 storage_failed and no persistent change; "
        f"observed HTTP {observed['status']} body={observed['json'] or observed['text']} "
        f"changes={change_summary(before, after)} users={user_status_changes(before, after)}"
    )
    assert client.get("/me", headers=bearer(token)).status_code == 200
    assert query(db, "SELECT status FROM users WHERE id = ?", (user_id,))[0]["status"] == "active"


def test_fc02_rejected_registration_does_not_write(world):
    client, db, _database, _seed = world
    email, password = identity(81)
    assert register(client, email, password).status_code == 201
    cases = [
        (409, {"email": f" {email.upper()} ", "password": password + "x"}),
        (400, {"email": "not-an-email", "password": password}),
        (400, {"email": identity(82)[0], "password": "short"}),
        (400, {"email": identity(83)[0], "password": password, "role": "admin"}),
        (400, {"email": identity(84)[0], "password": password, "status": "suspended"}),
        (400, {"email": identity(85)[0]}),
    ]
    for expected, body in cases:
        before = snapshot(db)
        response = client.post("/register", json=body)
        _expect_unchanged("FC02", expected, response, before, snapshot(db))
    before = snapshot(db)
    malformed = client.post("/register", data="{", content_type="application/json")
    _expect_unchanged("FC02", 400, malformed, before, snapshot(db))


def test_fc02_rejected_login_does_not_write(world):
    client, db, _database, seed = world
    email, password = identity(86)
    assert register(client, email, password).status_code == 201
    suspended = query(db, "SELECT email FROM users WHERE status = 'suspended' ORDER BY email")[0]["email"]
    cases = [
        (401, {"email": email, "password": password + "-wrong"}),
        (401, {"email": suspended, "password": seed.SEEDED_PASSWORD + "-wrong"}),
        (403, {"email": suspended, "password": seed.SEEDED_PASSWORD}),
        (401, {"email": "missing-person@private.test", "password": password}),
        (400, {"email": email, "password": "short"}),
        (400, {"email": email}),
        (400, {"email": "customer01@market.test' OR '1'='1", "password": seed.SEEDED_PASSWORD}),
    ]
    for expected, body in cases:
        before = snapshot(db)
        response = client.post("/login", json=body)
        _expect_unchanged("FC02", expected, response, before, snapshot(db))
    before = snapshot(db)
    malformed = client.post("/login", data="not-json", content_type="text/plain")
    _expect_unchanged("FC02", 400, malformed, before, snapshot(db))


def test_fc06_login_does_not_succeed_when_session_insert_fails(world):
    client, db, _database, _seed = world
    email, password = identity(87)
    assert register(client, email, password).status_code == 201
    before = snapshot(db)
    install_trigger(db, SESSION_INSERT_FAILURE)
    observed = invoke(client, lambda: login(client, email, password))
    after = snapshot(db)
    token = observed["json"].get("token") if isinstance(observed["json"], dict) else None
    assert observed["status"] == 500 and observed["json"] == {"error": "storage_failed"} and token is None and after == before, (
        f"FC06 expected HTTP 500 storage_failed, no token, and no database change; "
        f"observed HTTP {observed['status']} body={observed['json'] or observed['text']} "
        f"changes={change_summary(before, after)}"
    )
