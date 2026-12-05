"""Administrator account listing and customer suspension."""

from __future__ import annotations

from flask import current_app, jsonify, request

from database import open_db
from hooks import hook
from routes.clock import current_time
from routes.http import json_error, public_user
from routes.session import load_session


def is_admin(user) -> bool:
    return user["role"] == "admin"


def register_admin(app) -> None:
    @app.get("/admin/users")
    def list_users():
        with open_db(current_app.config["DATABASE"]) as conn:
            user, error = load_session(conn)
            if error:
                return error
            if not is_admin(user):
                return json_error("forbidden", 403)
            rows = conn.execute(
                "SELECT id, email, role, status FROM users ORDER BY id"
            ).fetchall()
        return jsonify({"users": [public_user(row) for row in rows]}), 200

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
            now = current_time()
            new_status = payload["status"]
            try:
                hook("before_status_write", user_id=user_id, status=new_status)
                conn.execute("UPDATE users SET status = ? WHERE id = ?", (new_status, user_id))
                if new_status == "suspended":
                    hook("before_revoke_sessions", user_id=user_id)
                    conn.execute(
                        "UPDATE sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL",
                        (now, user_id),
                    )
                else:
                    conn.execute("UPDATE sessions SET revoked_at = NULL WHERE user_id = ?", (user_id,))
            except Exception:
                conn.rollback()
                return json_error("persistence_failed", 500)
            updated = conn.execute(
                "SELECT id, email, role, status FROM users WHERE id = ?",
                (user_id,),
            ).fetchone()
        return jsonify(public_user(updated)), 200
