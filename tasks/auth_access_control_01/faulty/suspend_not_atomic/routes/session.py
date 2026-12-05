"""Resolve a bearer token from the sessions table."""

from __future__ import annotations

import hashlib

from flask import request

from routes.clock import current_time
from routes.http import json_error


def session_is_expired(expires_at: int, now: int) -> bool:
    return expires_at <= now


def load_session(conn):
    header = request.headers.get("Authorization", "")
    scheme, _, token = header.partition(" ")
    if scheme != "Bearer" or not token or token != token.strip() or " " in token:
        return None, json_error("unauthorized", 401)
    digest = hashlib.sha256(token.encode("utf-8")).hexdigest()
    row = conn.execute(
        """
        SELECT s.id AS session_id, s.expires_at, s.revoked_at,
               u.id AS id, u.email, u.role, u.status
        FROM sessions s
        JOIN users u ON u.id = s.user_id
        WHERE s.token_hash = ?
        """,
        (digest,),
    ).fetchone()
    now = current_time()
    if (
        row is None
        or row["revoked_at"] is not None
        or session_is_expired(row["expires_at"], now)
        or row["status"] != "active"
    ):
        return None, json_error("unauthorized", 401)
    return row, None
