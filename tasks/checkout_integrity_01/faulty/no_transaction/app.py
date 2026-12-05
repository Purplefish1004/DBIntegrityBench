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

    def rollback():
        if g.db.in_transaction:
            g.db.rollback()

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
        body = request.get_json(silent=True)
        if not isinstance(body, dict):
            return jsonify(error="A JSON object is required"), 400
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
        connection = g.db
        try:
            connection.execute("BEGIN IMMEDIATE")
            cart = connection.execute(
                """
                SELECT p.id AS product_id, p.price_cents, p.stock_quantity, ci.quantity
                FROM carts c
                JOIN cart_items ci ON ci.cart_id = c.id
                JOIN products p ON p.id = ci.product_id
                WHERE c.user_id = ?
                ORDER BY p.id
                """,
                (g.user_id,),
            ).fetchall()
            if not cart:
                rollback()
                return jsonify(error="Cart is empty"), 400
            for item in cart:
                if type(item["quantity"]) is not int or item["quantity"] <= 0:
                    rollback()
                    return jsonify(error="Invalid quantity"), 400
                if item["stock_quantity"] < item["quantity"]:
                    rollback()
                    return jsonify(error="Insufficient inventory"), 409
                hook(
                    "after_stock_check",
                    user_id=g.user_id,
                    product_id=item["product_id"],
                    quantity=item["quantity"],
                    available=item["stock_quantity"],
                )

            total_cents = sum(item["price_cents"] * item["quantity"] for item in cart)
            for item in cart:
                cursor = connection.execute(
                    """
                    UPDATE products
                    SET stock_quantity = stock_quantity - ?
                    WHERE id = ? AND stock_quantity >= ?
                    """,
                    (item["quantity"], item["product_id"], item["quantity"]),
                )
                if cursor.rowcount != 1:
                    raise RuntimeError("Inventory changed during checkout")

            connection.commit()
            hook(
                "before_order_insert",
                user_id=g.user_id,
                total_cents=total_cents,
                inventory_decremented=True,
                connection=connection,
            )
            order_cursor = connection.execute(
                "INSERT INTO orders (user_id, status, total_cents) VALUES (?, 'placed', ?)",
                (g.user_id, total_cents),
            )
            order_id = order_cursor.lastrowid
            for item in cart:
                connection.execute(
                    """
                    INSERT INTO order_items
                        (order_id, product_id, quantity, unit_price_cents)
                    VALUES (?, ?, ?, ?)
                    """,
                    (order_id, item["product_id"], item["quantity"], item["price_cents"]),
                )
            connection.execute(
                "DELETE FROM cart_items WHERE cart_id = (SELECT id FROM carts WHERE user_id = ?)",
                (g.user_id,),
            )
            connection.commit()
            order_items = [
                {
                    "product_id": item["product_id"],
                    "quantity": item["quantity"],
                    "unit_price_cents": item["price_cents"],
                }
                for item in cart
            ]
            return jsonify(
                order={
                    "id": order_id,
                    "status": "placed",
                    "total_cents": total_cents,
                    "items": order_items,
                }
            ), 201
        except sqlite3.OperationalError as error:
            rollback()
            if "locked" in str(error).casefold():
                return jsonify(error="Inventory is being checked out; retry"), 409
            return jsonify(error="Checkout failed"), 500
        except Exception:
            rollback()
            return jsonify(error="Checkout failed"), 500

    @app.post("/orders/<int:order_id>/cancel")
    @authenticated
    def cancel_order(order_id):
        connection = g.db
        try:
            connection.execute("BEGIN IMMEDIATE")
            order = connection.execute(
                "SELECT id, user_id, status FROM orders WHERE id = ?",
                (order_id,),
            ).fetchone()
            if order is None or order["user_id"] != g.user_id:
                rollback()
                return jsonify(error="Order not found"), 404
            if order["status"] == "cancelled":
                connection.commit()
                return jsonify(order={"id": order_id, "status": "cancelled"}), 200
            if order["status"] != "placed":
                rollback()
                return jsonify(error="Order cannot be cancelled"), 409

            items = connection.execute(
                "SELECT product_id, quantity FROM order_items WHERE order_id = ?",
                (order_id,),
            ).fetchall()
            hook(
                "before_cancel_restore",
                user_id=g.user_id,
                order_id=order_id,
                connection=connection,
            )
            for item in items:
                connection.execute(
                    """
                    UPDATE products
                    SET stock_quantity = stock_quantity + ?
                    WHERE id = ?
                    """,
                    (item["quantity"], item["product_id"]),
                )
            cursor = connection.execute(
                """
                UPDATE orders SET status = 'cancelled'
                WHERE id = ? AND user_id = ? AND status = 'placed'
                """,
                (order_id, g.user_id),
            )
            if cursor.rowcount != 1:
                raise RuntimeError("Order status changed during cancellation")
            connection.commit()
            return jsonify(order={"id": order_id, "status": "cancelled"}), 200
        except sqlite3.OperationalError as error:
            rollback()
            if "locked" in str(error).casefold():
                return jsonify(error="Order is being updated; retry"), 409
            return jsonify(error="Cancellation failed"), 500
        except Exception:
            rollback()
            return jsonify(error="Cancellation failed"), 500

    return app
