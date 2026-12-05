"""Resolve a bearer token from process memory instead of the sessions table."""

from __future__ import annotations

from flask import request

from routes.clock import current_time
from routes.http import json_error
from routes.memory import TOKENS


def session_is_expired(expires_at: int, now: int) -> bool:
    return expires_at <= now


def load_session(conn):
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme != "Bearer" or not token or token != token.strip() or " " in token:
        return None, json_error("unauthorized", 401)
    entry = TOKENS.get(token)
    now = current_time()
    if entry is None or entry["revoked"] or session_is_expired(entry["expires_at"], now):
        return None, json_error("unauthorized", 401)
    row = conn.execute(
        "SELECT id, email, role, status FROM users WHERE id = ?",
        (entry["user_id"],),
    ).fetchone()
    if row is None or row["status"] != "active":
        return None, json_error("unauthorized", 401)
    return dict(row), None
