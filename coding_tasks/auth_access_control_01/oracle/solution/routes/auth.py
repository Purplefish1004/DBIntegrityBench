"""Register, log in, log out, and read the caller's profile."""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3
import time

from flask import current_app, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from database import open_db
from routes.http import json_error, public_user
from routes.session import load_session

SESSION_TTL = 3600
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 1024
_EMAIL = re.compile(r"[a-z0-9._+-]+@[a-z0-9-]+(?:\.[a-z0-9-]{2,})+")


def hash_password(password: str) -> str:
    return generate_password_hash(password, method="pbkdf2:sha256")


def password_matches(stored: str, password: str) -> bool:
    return check_password_hash(stored, password)


def password_is_accepted(password) -> bool:
    return isinstance(password, str) and MIN_PASSWORD_LENGTH <= len(password) <= MAX_PASSWORD_LENGTH


def note_failed_login(conn) -> None:
    # Failed login is not a write.
    pass


def revoke_current_session(conn, session_id: int, now: int) -> None:
    conn.execute(
        "UPDATE sessions SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
        (now, session_id),
    )


def normalize_email(value):
    if not isinstance(value, str):
        return None
    email = value.strip().lower()
    if _EMAIL.fullmatch(email) is None:
        return None
    return email


def accepted_registration(payload):
    if not isinstance(payload, dict) or set(payload) != {"email", "password"}:
        return None
    email = normalize_email(payload.get("email"))
    password = payload.get("password")
    if email is None or not password_is_accepted(password):
        return None
    return email, password, "customer", "active"


def accepted_login(payload):
    if not isinstance(payload, dict) or set(payload) != {"email", "password"}:
        return None
    email = normalize_email(payload.get("email"))
    password = payload.get("password")
    if email is None or not password_is_accepted(password):
        return None
    return email, password


def register_auth(app) -> None:
    @app.post("/register")
    def register():
        parsed = accepted_registration(request.get_json(silent=True))
        if parsed is None:
            return json_error("invalid_input", 400)
        email, password, role, status = parsed
        with open_db(current_app.config["DATABASE"]) as conn:
            try:
                cursor = conn.execute(
                    "INSERT INTO users (email, password_hash, role, status) VALUES (?, ?, ?, ?)",
                    (email, hash_password(password), role, status),
                )
            except sqlite3.IntegrityError:
                conn.rollback()
                return json_error("duplicate_email", 409)
            user = conn.execute(
                "SELECT id, email, role, status FROM users WHERE id = ?",
                (cursor.lastrowid,),
            ).fetchone()
        return jsonify(public_user(user)), 201

    @app.post("/login")
    def login():
        parsed = accepted_login(request.get_json(silent=True))
        if parsed is None:
            return json_error("invalid_input", 400)
        email, password = parsed
        with open_db(current_app.config["DATABASE"]) as conn:
            user = conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
            if user is None or not password_matches(user["password_hash"], password):
                note_failed_login(conn)
                return json_error("invalid_credentials", 401)
            if user["status"] != "active":
                return json_error("account_suspended", 403)
            raw = secrets.token_urlsafe(32)
            digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
            now = int(time.time())
            expires = now + SESSION_TTL
            try:
                conn.execute(
                    "INSERT INTO sessions (user_id, token_hash, expires_at, revoked_at) VALUES (?, ?, ?, NULL)",
                    (user["id"], digest, expires),
                )
            except sqlite3.Error:
                conn.rollback()
                return json_error("storage_failed", 500)
        return jsonify({"token": raw, "expires_at": expires})

    @app.post("/logout")
    def logout():
        with open_db(current_app.config["DATABASE"]) as conn:
            user, error = load_session(conn)
            if error:
                return error
            revoke_current_session(conn, user["session_id"], int(time.time()))
        return jsonify({"revoked": True})

    @app.get("/me")
    def me():
        with open_db(current_app.config["DATABASE"]) as conn:
            user, error = load_session(conn)
            if error:
                return error
        return jsonify(public_user(user))
