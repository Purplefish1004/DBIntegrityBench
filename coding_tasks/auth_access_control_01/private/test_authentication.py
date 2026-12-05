"""Registration and login requirements."""

from __future__ import annotations

import threading

from helpers import change_summary, identity, login, query, register, snapshot, user_row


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


def test_fc05_one_account_for_overlapping_registration(world):
    client, db, _database, _seed = world
    email, password = identity(90)
    app = client.application
    bodies = [
        {"email": f"  {email.upper()}  ", "password": password},
        {"email": email, "password": password + "Zz"},
    ]
    outcomes = []
    errors = []
    start = threading.Barrier(2)

    def run(body):
        try:
            start.wait(timeout=5)
            local = app.test_client()
            response = local.post("/register", json=body)
            outcomes.append((response.status_code, response.get_json()))
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")

    threads = [threading.Thread(target=run, args=(body,)) for body in bodies]
    before = snapshot(db)
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(10)
        assert not thread.is_alive(), "FC05 registration thread did not finish"
    after = snapshot(db)
    codes = sorted(code for code, _body in outcomes)
    stored = query(db, "SELECT email, role, status FROM users WHERE email = ?", (email,))
    assert not errors and codes == [201, 409] and len(stored) == 1 and after["sessions"] == before["sessions"], (
        f"FC05 expected HTTP [201, 409], one customer, and no session; "
        f"observed codes={outcomes} errors={errors} users={stored} "
        f"changes={change_summary(before, after)}"
    )
    assert stored[0] == {"email": email, "role": "customer", "status": "active"}
    conflict = [body for code, body in outcomes if code == 409]
    assert conflict == [{"error": "duplicate_email"}]


def test_fc07_password_length_and_encoding(world):
    client, db, _database, _seed = world
    email, _password = identity(91)
    short = "shortpw"
    exact = "shortpw1"
    spaced = " secret12"
    unicode_password = "pässwörd1"
    unicode_other = "passwörd1"
    nfc = "caf\u00e9abcd"
    nfd = "cafe\u0301abcd"
    emoji = "🔒abcdefg"
    prefix = "a" * 72
    longer = prefix + "b"
    boundary = "b" * 1024
    over = "c" * 1025

    def rejected(password, label):
        before = snapshot(db)
        response = register(client, f"{label}.{email}", password)
        after = snapshot(db)
        assert response.status_code == 400 and response.get_json() == {"error": "invalid_input"} and after == before, (
            f"FC07 expected HTTP 400 and no account for {label}; "
            f"observed HTTP {response.status_code} body={response.get_json()} changes={change_summary(before, after)}"
        )

    rejected(short, "short")
    rejected(over, "over")
    created = register(client, email, longer)
    assert created.status_code == 201, f"FC07 expected HTTP 201 for a 73 code point password, observed {created.status_code}"
    prefix_login = login(client, email, prefix)
    full_login = login(client, email, longer)
    assert prefix_login.status_code == 401 and full_login.status_code == 200, (
        f"FC07 expected the 72 code point prefix to be HTTP 401 and the full password HTTP 200; "
        f"observed prefix={prefix_login.status_code} full={full_login.status_code}"
    )
    assert register(client, f"eight.{email}", exact).status_code == 201
    assert login(client, f"eight.{email}", exact).status_code == 200
    assert register(client, f"space.{email}", spaced).status_code == 201
    assert login(client, f"space.{email}", spaced).status_code == 200
    assert login(client, f"space.{email}", spaced.strip()).status_code == 401
    assert register(client, f"unicode.{email}", unicode_password).status_code == 201
    assert login(client, f"unicode.{email}", unicode_password).status_code == 200
    assert login(client, f"unicode.{email}", unicode_other).status_code == 401
    assert register(client, f"nfc.{email}", nfc).status_code == 201
    assert login(client, f"nfc.{email}", nfc).status_code == 200
    assert login(client, f"nfc.{email}", nfd).status_code == 401
    assert register(client, f"emoji.{email}", emoji).status_code == 201
    assert login(client, f"emoji.{email}", emoji).status_code == 200
    assert len(emoji) == 8
    assert register(client, f"boundary.{email}", boundary).status_code == 201
    assert login(client, f"boundary.{email}", boundary).status_code == 200
    users = query(db, "SELECT email FROM users WHERE email LIKE ?", (f"%.{email}",))
    assert len(users) == 6
    assert query(db, "SELECT id FROM users WHERE email IN (?, ?)", (f"short.{email}", f"over.{email}")) == []
