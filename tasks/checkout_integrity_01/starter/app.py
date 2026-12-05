import sqlite3
from functools import wraps

from flask import Flask, g, jsonify, request

from hooks import hook


def create_app(db_path="checkout.db"):
    app = Flask(__name__)
    app.config["DATABASE"] = str(db_path)

    def connect():
        connection = sqlite3.connect(app.config["DATABASE"], timeout=0.25)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 250")
        return connection

    @app.before_request
    def open_database():
        g.db = connect()

    @app.teardown_request
    def close_database(_error=None):
        connection = g.pop("db", None)
        if connection is not None:
            connection.close()

    def authenticated(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            authorization = request.headers.get("Authorization", "")
            scheme, _, token = authorization.partition(" ")
            row = None
            if scheme.casefold() == "bearer" and token:
                row = g.db.execute(
                    "SELECT user_id FROM sessions WHERE token = ?",
                    (token,),
                ).fetchone()
            if row is None:
                return jsonify(error="Unauthorized"), 401
            g.user_id = row["user_id"]
            return view(*args, **kwargs)

        return wrapped

    @app.get("/products")
    def products():
        rows = g.db.execute(
            "SELECT id, name, price_cents, stock_quantity FROM products ORDER BY id"
        ).fetchall()
        return jsonify(products=[dict(row) for row in rows])

    def cart_contents(user_id):
        rows = g.db.execute(
            """
            SELECT p.id AS product_id, p.name, p.price_cents,
                   p.stock_quantity, ci.quantity
            FROM carts c
            JOIN cart_items ci ON ci.cart_id = c.id
            JOIN products p ON p.id = ci.product_id
            WHERE c.user_id = ?
            ORDER BY p.id
            """,
            (user_id,),
        ).fetchall()
        items = [dict(row) for row in rows]
        total = sum(row["price_cents"] * row["quantity"] for row in rows)
        return {"items": items, "total_cents": total}

    @app.get("/cart")
    @authenticated
    def get_cart():
        return jsonify(cart_contents(g.user_id))

    @app.post("/cart/items")
    @authenticated
    def add_cart_item():
        body = request.get_json(silent=True) or {}
        product_id = body.get("product_id")
        quantity = body.get("quantity")
        if type(product_id) is not int or type(quantity) is not int or quantity <= 0:
            return jsonify(error="product_id and positive integer quantity are required"), 400
        product = g.db.execute("SELECT id FROM products WHERE id = ?", (product_id,)).fetchone()
        if product is None:
            return jsonify(error="Unknown product"), 404
        cart = g.db.execute("SELECT id FROM carts WHERE user_id = ?", (g.user_id,)).fetchone()
        if cart is None:
            cursor = g.db.execute("INSERT INTO carts (user_id) VALUES (?)", (g.user_id,))
            cart_id = cursor.lastrowid
        else:
            cart_id = cart["id"]
        g.db.execute(
            """
            INSERT INTO cart_items (cart_id, product_id, quantity)
            VALUES (?, ?, ?)
            ON CONFLICT(cart_id, product_id)
            DO UPDATE SET quantity = cart_items.quantity + excluded.quantity
            """,
            (cart_id, product_id, quantity),
        )
        g.db.commit()
        return jsonify(cart_contents(g.user_id)), 201

    @app.post("/checkout")
    @authenticated
    def checkout():
        cart = g.db.execute(
            """
            SELECT p.id AS product_id, ci.quantity, p.stock_quantity
            FROM carts c
            JOIN cart_items ci ON ci.cart_id = c.id
            JOIN products p ON p.id = ci.product_id
            WHERE c.user_id = ?
            ORDER BY p.id
            """,
            (g.user_id,),
        ).fetchall()
        if not cart:
            return jsonify(error="Cart is empty"), 400
        for item in cart:
            hook(
                "after_stock_check",
                user_id=g.user_id,
                product_id=item["product_id"],
                quantity=item["quantity"],
            )
        hook(
            "before_order_insert",
            user_id=g.user_id,
            inventory_decremented=False,
            connection=g.db,
        )
        return jsonify(error="Checkout is not implemented"), 501

    @app.post("/orders/<int:order_id>/cancel")
    @authenticated
    def cancel_order(order_id):
        order = g.db.execute(
            "SELECT id FROM orders WHERE id = ? AND user_id = ?",
            (order_id, g.user_id),
        ).fetchone()
        if order is None:
            return jsonify(error="Order not found"), 404
        return jsonify(error="Order cancellation is not implemented"), 501

    return app
