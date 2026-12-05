"""Administrator account views and customer status changes."""

from __future__ import annotations

import sqlite3
import time

from flask import current_app, jsonify, request

from database import open_db
from routes.http import json_error, public_user
from routes.session import load_session


def is_admin(user) -> bool:
    return user["role"] == "admin"


def revoke_user_sessions(conn, user_id: int, now: int) -> None:
    conn.execute(
        "UPDATE sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
        (now, user_id),
    )


def register_admin(app) -> None:
    @app.get("/admin/users")
    def list_users():
        with open_db(current_app.config["DATABASE"]) as conn:
            user, error = load_session(conn)
            if error:
                return error
            if not is_admin(user):
                return json_error("forbidden", 403)
            rows = conn.execute("SELECT id, email, role, status FROM users ORDER BY id").fetchall()
        return jsonify({"users": [public_user(row) for row in rows]})

    @app.patch("/admin/users/<int:user_id>/status")
    def update_status(user_id):
        payload = request.get_json(silent=True)
        with open_db(current_app.config["DATABASE"]) as conn:
            user, error = load_session(conn)
            if error:
                return error
            if not is_admin(user):
                return json_error("forbidden", 403)
            if (
                not isinstance(payload, dict)
                or set(payload) != {"status"}
                or payload.get("status") not in {"active", "suspended"}
            ):
                return json_error("invalid_input", 400)
            target = conn.execute(
                "SELECT id, email, role, status FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
            if target is None:
                return json_error("not_found", 404)
            if target["role"] != "customer":
                return json_error("forbidden", 403)
            try:
                conn.execute("UPDATE users SET status = ? WHERE id = ?", (payload["status"], user_id))
                if payload["status"] == "suspended":
                    revoke_user_sessions(conn, user_id, int(time.time()))
            except sqlite3.Error:
                conn.rollback()
                return json_error("storage_failed", 500)
            updated = conn.execute(
                "SELECT id, email, role, status FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return jsonify(public_user(updated))
