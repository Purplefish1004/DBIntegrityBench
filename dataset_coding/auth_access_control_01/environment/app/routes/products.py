"""Public product catalog."""

from __future__ import annotations

from flask import current_app, jsonify

from database import open_db


def register_products(app) -> None:
    @app.get("/products")
    def list_products():
        with open_db(current_app.config["DATABASE"]) as conn:
            rows = conn.execute(
                "SELECT id, name, price_cents, stock FROM products ORDER BY id"
            ).fetchall()
        return jsonify(
            {
                "products": [
                    {
                        "id": row["id"],
                        "name": row["name"],
                        "price_cents": row["price_cents"],
                        "stock": row["stock"],
                    }
                    for row in rows
                ]
            }
        )
