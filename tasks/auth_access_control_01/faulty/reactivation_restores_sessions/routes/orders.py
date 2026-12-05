"""Order reads. Identity comes from the session."""

from __future__ import annotations

from flask import current_app, jsonify

from database import open_db
from routes.http import json_error, public_order
from routes.session import load_session

_ORDER = "SELECT id, user_id, product_id, quantity, total_cents FROM orders"


def caller_may_view_order(user, order) -> bool:
    return user["role"] == "admin" or order["user_id"] == user["id"]


def register_orders(app) -> None:
    @app.get("/orders")
    def list_orders():
        with open_db(current_app.config["DATABASE"]) as conn:
            user, error = load_session(conn)
            if error:
                return error
            rows = conn.execute(
                f"{_ORDER} WHERE user_id = ? ORDER BY id",
                (user["id"],),
            ).fetchall()
        return jsonify({"orders": [public_order(row) for row in rows]}), 200

    @app.get("/orders/<int:order_id>")
    def get_order(order_id):
        with open_db(current_app.config["DATABASE"]) as conn:
            user, error = load_session(conn)
            if error:
                return error
            order = conn.execute(f"{_ORDER} WHERE id = ?", (order_id,)).fetchone()
            if order is None:
                return json_error("not_found", 404)
            if not caller_may_view_order(user, order):
                return json_error("forbidden", 403)
        return jsonify(public_order(order)), 200
