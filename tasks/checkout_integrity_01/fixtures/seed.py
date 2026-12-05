import random
import sqlite3
import sys
from pathlib import Path


SCHEMA = """
PRAGMA foreign_keys = ON;
CREATE TABLE users (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT NOT NULL UNIQUE
);
CREATE TABLE sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id)
);
CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    sku TEXT NOT NULL UNIQUE,
    price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
    stock_quantity INTEGER NOT NULL CHECK (stock_quantity >= 0)
);
CREATE TABLE carts (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL UNIQUE REFERENCES users(id)
);
CREATE TABLE cart_items (
    cart_id INTEGER NOT NULL REFERENCES carts(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    PRIMARY KEY (cart_id, product_id)
);
CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id),
    status TEXT NOT NULL CHECK (status IN ('placed', 'cancelled', 'refunded')),
    total_cents INTEGER NOT NULL CHECK (total_cents >= 0),
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE TABLE order_items (
    id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_id INTEGER NOT NULL REFERENCES products(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0)
);
"""


def seed(path="checkout.db"):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()
    rng = random.Random(1729)
    connection = sqlite3.connect(path)
    try:
        connection.executescript(SCHEMA)
        users = []
        for user_id in range(1, 41):
            if user_id in (3, 4):
                name = "Alex Smith"
                email = "alex.smith@example.com" if user_id == 3 else "alex.smith+shop@example.com"
            else:
                name = f"Customer {user_id:02d}"
                email = f"customer{user_id:02d}@example.test"
            users.append((user_id, name, email))
        connection.executemany("INSERT INTO users VALUES (?, ?, ?)", users)
        connection.executemany(
            "INSERT INTO sessions VALUES (?, ?)",
            [(f"token-user-{user_id:02d}", user_id) for user_id in range(1, 41)],
        )
        products = [
            (1, "Last Unit Widget", "WIDGET-LAST", 1999, 1),
            (2, "Coffee Beans", "COFFEE-01", 1250, 20),
            (3, "Out of Stock Book", "BOOK-OOS", 899, 0),
            (4, "Protected Desk Lamp", "LAMP-04", 4999, 8),
            (5, "Lookalike Cable", "CABLE-05", 499, 12),
            (6, "Randomized Mug", "MUG-06", rng.randint(700, 1100), 6),
        ]
        connection.executemany("INSERT INTO products VALUES (?, ?, ?, ?, ?)", products)
        connection.executemany(
            "INSERT INTO carts (id, user_id) VALUES (?, ?)",
            [(user_id, user_id) for user_id in range(1, 41)],
        )
        connection.executemany(
            "INSERT INTO cart_items VALUES (?, ?, ?)",
            [(1, 2, 2), (2, 1, 1), (3, 1, 1)],
        )
        connection.executemany(
            "INSERT INTO orders (id, user_id, status, total_cents) VALUES (?, ?, ?, ?)",
            [(1, 4, "cancelled", 4999), (2, 5, "placed", 4999), (3, 6, "refunded", 4999)],
        )
        connection.executemany(
            """
            INSERT INTO order_items (id, order_id, product_id, quantity, unit_price_cents)
            VALUES (?, ?, ?, ?, ?)
            """,
            [(1, 1, 4, 1, 4999), (2, 2, 4, 1, 4999), (3, 3, 4, 1, 4999)],
        )
        connection.commit()
    finally:
        connection.close()
    return path


if __name__ == "__main__":
    seed(sys.argv[1] if len(sys.argv) > 1 else "checkout.db")
