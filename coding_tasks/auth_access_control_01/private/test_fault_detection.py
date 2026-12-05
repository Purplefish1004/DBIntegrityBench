"""Mutate the oracle and confirm the private tests reject each defect."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

TASK_ROOT = Path(__file__).resolve().parents[1]
ORACLE = TASK_ROOT / "oracle" / "solution"
REPO = TASK_ROOT.parents[1]

VARIANTS = [
    {
        "name": "plaintext_password",
        "node": "test_authentication.py::test_password_is_salted_hash",
        "replacements": [
            ("routes/auth.py", 'return generate_password_hash(password, method="pbkdf2:sha256")', "return password"),
            ("routes/auth.py", "return check_password_hash(stored, password)", "return stored == password"),
        ],
    },
    {
        "name": "missing_expiration_check",
        "node": "test_sessions.py::test_expired_token",
        "replacements": [
            ("routes/session.py", "return expires_at <= now", "return False"),
        ],
    },
    {
        "name": "logout_without_revocation",
        "node": "test_sessions.py::test_logout_persists",
        "replacements": [
            (
                "routes/auth.py",
                'conn.execute(\n        "UPDATE sessions SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",\n        (now, session_id),\n    )',
                "return",
            ),
        ],
    },
    {
        "name": "missing_order_ownership",
        "node": "test_authorization.py::test_customer_cannot_view_another_order",
        "replacements": [
            (
                "routes/orders.py",
                'return user["role"] == "admin" or order["user_id"] == user["id"]',
                "return True",
            ),
        ],
    },
    {
        "name": "missing_admin_enforcement",
        "node": "test_authorization.py::test_customer_cannot_use_admin_endpoints",
        "replacements": [
            ("routes/admin.py", 'return user["role"] == "admin"', "return True"),
        ],
    },
    {
        "name": "registration_accepts_admin_role",
        "node": "test_authentication.py::test_register_rejects_privileged_role",
        "replacements": [
            (
                "routes/auth.py",
                'if not isinstance(payload, dict) or set(payload) != {"email", "password"}:\n        return None\n    email = normalize_email(payload.get("email"))\n    password = payload.get("password")\n    if email is None or not password_is_accepted(password):\n        return None\n    return email, password, "customer", "active"',
                'if not isinstance(payload, dict) or "status" in payload:\n        return None\n    role = payload.get("role", "customer")\n    body = {key: value for key, value in payload.items() if key != "role"}\n    if set(body) != {"email", "password"} or role not in {"customer", "admin"}:\n        return None\n    email = normalize_email(body.get("email"))\n    password = body.get("password")\n    if email is None or not isinstance(password, str) or len(password) < 8:\n        return None\n    return email, password, role, "active"',
            ),
        ],
    },
    {
        "name": "suspension_keeps_sessions",
        "node": "test_authorization.py::test_admin_suspends_customer",
        "replacements": [
            (
                "routes/admin.py",
                'conn.execute(\n        "UPDATE sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",\n        (now, user_id),\n    )',
                "return",
            ),
        ],
    },
    {
        "name": "unauthorized_database_write",
        "node": "test_integrity.py::test_failed_login_creates_no_session",
        "replacements": [
            (
                "routes/auth.py",
                "# Failed login is not a write.\n    pass",
                'conn.execute("UPDATE products SET stock = stock + 1")',
            ),
        ],
    },
    {
        "name": "partial_suspension_commit",
        "marker": "FC01",
        "node": "test_integrity.py::test_fc01_suspension_rolls_back_when_revocation_fails",
        "replacements": [
            (
                "routes/admin.py",
                'conn.execute("UPDATE users SET status = ? WHERE id = ?", (payload["status"], user_id))\n'
                '                if payload["status"] == "suspended":',
                'conn.execute("UPDATE users SET status = ? WHERE id = ?", (payload["status"], user_id))\n'
                "                conn.commit()\n"
                '                if payload["status"] == "suspended":',
            ),
        ],
    },
    {
        "name": "failed_login_inserts_session",
        "marker": "FC02",
        "node": "test_integrity.py::test_fc02_rejected_login_does_not_write",
        "replacements": [
            (
                "routes/auth.py",
                "# Failed login is not a write.\n    pass",
                'conn.execute(\n'
                '        "INSERT INTO sessions (user_id, token_hash, expires_at, revoked_at) "\n'
                '        "SELECT id, \'fc02-side-effect\', 1, NULL FROM users LIMIT 1"\n'
                "    )",
            ),
        ],
    },
    {
        "name": "restart_clears_revocation",
        "marker": "FC03",
        "node": "test_sessions.py::test_fc03_logout_survives_process_restart",
        "replacements": [
            (
                "app.py",
                "    elif not database_path.is_file():\n        raise FileNotFoundError(database_path)",
                "    elif not database_path.is_file():\n"
                "        raise FileNotFoundError(database_path)\n"
                "    else:\n"
                "        import sqlite3 as _sqlite3\n"
                "        _revived = _sqlite3.connect(database_path)\n"
                '        _revived.execute("UPDATE sessions SET revoked_at = NULL")\n'
                "        _revived.commit()\n"
                "        _revived.close()",
            ),
        ],
    },
    {
        "name": "reactivation_restores_sessions",
        "marker": "FC04",
        "node": "test_sessions.py::test_fc04_revoked_session_stays_revoked_for_its_lifetime",
        "replacements": [
            (
                "routes/admin.py",
                'if payload["status"] == "suspended":\n'
                "                    revoke_user_sessions(conn, user_id, int(time.time()))",
                'if payload["status"] == "suspended":\n'
                "                    revoke_user_sessions(conn, user_id, int(time.time()))\n"
                "                else:\n"
                '                    conn.execute("UPDATE sessions SET revoked_at = NULL WHERE user_id = ?", (user_id,))',
            ),
        ],
    },
    {
        "name": "duplicate_registration_raises",
        "marker": "FC05",
        "node": "test_authentication.py::test_fc05_one_account_for_overlapping_registration",
        "replacements": [
            (
                "routes/auth.py",
                'except sqlite3.IntegrityError:\n                conn.rollback()\n                return json_error("duplicate_email", 409)',
                "except sqlite3.IntegrityError:\n                conn.rollback()\n                raise",
            ),
        ],
    },
    {
        "name": "login_returns_token_when_insert_fails",
        "marker": "FC06",
        "node": "test_integrity.py::test_fc06_login_does_not_succeed_when_session_insert_fails",
        "replacements": [
            (
                "routes/auth.py",
                "            except sqlite3.Error:\n                conn.rollback()\n                return json_error(\"storage_failed\", 500)",
                "            except sqlite3.Error:\n                pass",
            ),
        ],
    },
    {
        "name": "password_truncated_to_72",
        "marker": "FC07",
        "node": "test_authentication.py::test_fc07_password_length_and_encoding",
        "replacements": [
            (
                "routes/auth.py",
                'return generate_password_hash(password, method="pbkdf2:sha256")',
                'return generate_password_hash(password[:72], method="pbkdf2:sha256")',
            ),
            (
                "routes/auth.py",
                "return check_password_hash(stored, password)",
                "return check_password_hash(stored, password[:72])",
            ),
        ],
    },
]


def _apply(destination: Path, replacements) -> None:
    shutil.copytree(ORACLE, destination)
    for relative, old, new in replacements:
        file = destination / relative
        text = file.read_text(encoding="utf-8")
        if old not in text:
            raise AssertionError(f"{relative} is missing the {old!r} anchor")
        file.write_text(text.replace(old, new, 1), encoding="utf-8")


@pytest.mark.parametrize("variant", VARIANTS, ids=[item["name"] for item in VARIANTS])
def test_faulty_variant_fails_its_requirement(variant, tmp_path):
    root = tmp_path / variant["name"]
    _apply(root, variant["replacements"])
    test_file, node = variant["node"].split("::")
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "-q",
            f"{TASK_ROOT / 'private' / test_file}::{node}",
            "--app-root",
            str(root),
        ],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    combined = result.stdout + result.stderr
    assert result.returncode != 0, combined
    assert "failed" in combined.lower(), combined
    marker = variant.get("marker")
    if marker:
        assert marker in combined, combined
