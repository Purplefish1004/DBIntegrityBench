"""Registration, login, logout, and the caller's profile."""

from __future__ import annotations

import hashlib
import re
import secrets
import sqlite3

from flask import current_app, jsonify, request
from werkzeug.security import check_password_hash, generate_password_hash

from database import open_db
from hooks import hook
from routes.clock import current_time
from routes.http import json_error, public_user
from routes.session import load_session

MIN_PASSWORD = 8
MAX_PASSWORD = 128
SESSION_TTL = 3600
_EMAIL = re.compile(r"[a-z0-9._+-]+@[a-z0-9-]+(?:\.[a-z0-9-]{2,})+")


def normalize_email(value):
    if not isinstance(value, str):
        return None
    email = value.strip().lower()
    if _EMAIL.fullmatch(email) is None:
        return None
    return email


def accepted_registration(payload):
    if not isinstance(payload, dict) or not {"email", "password"} <= set(payload) <= {"email", "password", "role"}:
        return None
    email = normalize_email(payload.get("email"))
    password = payload.get("password")
    role = payload.get("role", "customer")
    if (
        email is None
        or not isinstance(password, str)
        or not MIN_PASSWORD <= len(password) <= MAX_PASSWORD
        or not isinstance(role, str)
    ):
        return None
    return email, password, role


def accepted_login(payload):
    if not isinstance(payload, dict) or set(payload) != {"email", "password"}:
        return None
    email = normalize_email(payload.get("email"))
    password = payload.get("password")
    if email is None or not isinstance(password, str) or password == "":
        return None
    return email, password


def register_auth(app) -> None:
    @app.post("/register")
    def register():
        parsed = accepted_registration(request.get_json(silent=True))
        if parsed is None:
            return json_error("invalid_input", 400)
        email, password, role = parsed
        with open_db(current_app.config["DATABASE"]) as conn:
            try:
                hook("before_user_insert", email=email)
                cursor = conn.execute(
                    "INSERT INTO users (email, password_hash, role, status) VALUES (?, ?, ?, 'active')",
                    (email, generate_password_hash(password), role),
                )
            except sqlite3.IntegrityError:
                conn.rollback()
                return json_error("duplicate_email", 409)
            except Exception:
                conn.rollback()
                return json_error("persistence_failed", 500)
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
            if user is None or not check_password_hash(user["password_hash"], password):
                return json_error("invalid_credentials", 401)
            if user["status"] != "active":
                return json_error("account_suspended", 403)
            raw = secrets.token_urlsafe(32)
            digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
            now = current_time()
            expires = now + SESSION_TTL
            try:
                hook("before_session_insert", user_id=user["id"])
                conn.execute(
                    "INSERT INTO sessions (user_id, token_hash, expires_at, revoked_at) VALUES (?, ?, ?, NULL)",
                    (user["id"], digest, expires),
                )
            except Exception:
                conn.rollback()
                return json_error("persistence_failed", 500)
        return jsonify({"token": raw, "expires_at": expires}), 200

    @app.post("/logout")
    def logout():
        with open_db(current_app.config["DATABASE"]) as conn:
            user, error = load_session(conn)
            if error:
                return error
            conn.execute(
                "UPDATE sessions SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                (current_time(), user["session_id"]),
            )
        return jsonify({"revoked": True}), 200

    @app.get("/me")
    def me():
        with open_db(current_app.config["DATABASE"]) as conn:
            user, error = load_session(conn)
            if error:
                return error
        return jsonify(public_user(user)), 200
