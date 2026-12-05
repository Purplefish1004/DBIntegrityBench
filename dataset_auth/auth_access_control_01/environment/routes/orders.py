"""Order routes. Ownership checks are unfinished."""

from __future__ import annotations

from routes.http import json_error


def register_orders(app) -> None:
    @app.get("/orders")
    def list_orders():
        return json_error("not_implemented", 501, endpoint="GET /orders")

    @app.get("/orders/<int:order_id>")
    def get_order(order_id):
        return json_error("not_implemented", 501, endpoint="GET /orders/<id>")
