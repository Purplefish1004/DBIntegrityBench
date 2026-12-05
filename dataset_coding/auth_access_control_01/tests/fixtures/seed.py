"""Deterministic shop fixture. Uses only the standard library so the verifier can run this file alone."""

from __future__ import annotations

import hashlib
import random
import sqlite3
import sys
from pathlib import Path

SEED = 20251205
SEEDED_PASSWORD = "SeedPassword1"
EXPIRED_AT = 1_700_000_000
REVOKED_AT = 1_700_000_000
LIVE_EXPIRES_AT = 2_000_000_000

SCHEMA_SQL = """
CREATE TABLE users (
  id INTEGER PRIMARY KEY,
  email TEXT NOT NULL UNIQUE,
  password_hash TEXT NOT NULL,
  role TEXT NOT NULL CHECK (role IN ('customer', 'admin')),
  status TEXT NOT NULL CHECK (status IN ('active', 'suspended'))
);
CREATE TABLE sessions (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  token_hash TEXT NOT NULL UNIQUE,
  expires_at INTEGER NOT NULL,
  revoked_at INTEGER
);
CREATE TABLE products (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
  stock INTEGER NOT NULL CHECK (stock >= 0)
);
CREATE TABLE orders (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id),
  product_id INTEGER NOT NULL REFERENCES products(id),
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  total_cents INTEGER NOT NULL CHECK (total_cents >= 0)
);
"""

PRODUCT_NAMES = (
    "Cedar Mug",
    "Linen Tote",
    "Glass Bottle",
    "Wool Scarf",
    "Maple Board",
    "Tin Lantern",
    "Cotton Sheet",
    "Brass Key",
    "Clay Bowl",
    "Paper Journal",
    "Steel Spoon",
    "Oak Frame",
    "Silk Ribbon",
    "Copper Pan",
    "Birch Comb",
    "Slate Coaster",
    "Hemp Cord",
    "Amber Vial",
    "Quartz Tile",
    "Ink Bottle",
)


def fixture_password_hash(email: str) -> str:
    salt = hashlib.sha256(f"{SEED}:{email}".encode()).hexdigest()[:16]
    digest = hashlib.pbkdf2_hmac("sha256", SEEDED_PASSWORD.encode(), salt.encode(), 1000)
    return f"pbkdf2:sha256:1000${salt}${digest.hex()}"


def _user_specs() -> list[tuple[str, str, str]]:
    specs = [(f"customer{i:02d}@market.test", "customer", "active") for i in range(1, 38)]
    specs.extend(
        [
            ("ada.lovelace@market.test", "customer", "active"),
            ("ada.lovelace@market.example", "customer", "active"),
            ("adalovelace@market.test", "customer", "active"),
        ]
    )
    specs.extend((f"suspended{i:02d}@market.test", "customer", "suspended") for i in range(1, 6))
    specs.extend((f"admin{i:02d}@market.test", "admin", "active") for i in range(1, 4))
    return specs


def _unique_ids(rng: random.Random, count: int, forced: tuple[int, ...] = ()) -> list[int]:
    chosen: list[int] = []
    for item in forced:
        if item not in chosen:
            chosen.append(item)
    pool = list(range(1000, 5000))
    rng.shuffle(pool)
    for item in pool:
        if len(chosen) >= count:
            break
        if item not in chosen:
            chosen.append(item)
    if len(chosen) != count:
        raise RuntimeError("could not draw ids")
    rng.shuffle(chosen)
    return chosen


def build_fixture() -> dict:
    rng = random.Random(SEED)
    specs = _user_specs()
    user_ids = _unique_ids(rng, len(specs))
    users = []
    for user_id, (email, role, status) in zip(user_ids, specs):
        users.append(
            {
                "id": user_id,
                "email": email,
                "password_hash": fixture_password_hash(email),
                "role": role,
                "status": status,
            }
        )

    product_ids = _unique_ids(rng, len(PRODUCT_NAMES), (user_ids[0],))
    products = []
    for product_id, name in zip(product_ids, PRODUCT_NAMES):
        products.append(
            {
                "id": product_id,
                "name": name,
                "price_cents": rng.randint(100, 8000),
                "stock": rng.randint(0, 50),
            }
        )

    active_customers = [user for user in users if user["role"] == "customer" and user["status"] == "active"]
    admins = [user for user in users if user["role"] == "admin"]
    buyers = active_customers[:-8]
    prices = {product["id"]: product["price_cents"] for product in products}
    order_ids = _unique_ids(rng, 100, (user_ids[1],))
    orders = []
    for index, order_id in enumerate(order_ids):
        product = products[rng.randrange(len(products))]
        quantity = 1 + (index % 4)
        orders.append(
            {
                "id": order_id,
                "user_id": buyers[index % len(buyers)]["id"],
                "product_id": product["id"],
                "quantity": quantity,
                "total_cents": prices[product["id"]] * quantity,
            }
        )
    for order, admin in zip(orders[:3], admins):
        order["user_id"] = admin["id"]

    session_ids = _unique_ids(rng, 60, (product_ids[0],))
    suspended = [user for user in users if user["status"] == "suspended"]
    owners: list[tuple[dict, str]] = []
    for user in buyers[:10]:
        owners.extend([(user, "active"), (user, "active")])
    for user in buyers[10:15]:
        owners.append((user, "active"))
    for index in range(15):
        owners.append((buyers[15 + (index % 17)], "expired"))
    for index in range(12):
        owners.append((buyers[index], "revoked"))
    suspended_kinds = ("active", "active", "active", "revoked", "revoked", "revoked", "expired", "expired")
    for index, kind in enumerate(suspended_kinds):
        owners.append((suspended[index % len(suspended)], kind))

    sessions = []
    for number, (session_id, (user, kind)) in enumerate(zip(session_ids, owners)):
        if kind == "expired":
            expires_at = EXPIRED_AT
            revoked_at = None
        elif kind == "revoked":
            expires_at = LIVE_EXPIRES_AT
            revoked_at = REVOKED_AT
        else:
            expires_at = LIVE_EXPIRES_AT
            revoked_at = None
        sessions.append(
            {
                "id": session_id,
                "user_id": user["id"],
                "token_hash": hashlib.sha256(f"{SEED}:session:{number}".encode()).hexdigest(),
                "expires_at": expires_at,
                "revoked_at": revoked_at,
            }
        )

    _check_shape(users, products, orders, sessions)
    return {"users": users, "products": products, "orders": orders, "sessions": sessions}


def _check_shape(users, products, orders, sessions) -> None:
    active = [user for user in users if user["role"] == "customer" and user["status"] == "active"]
    suspended = [user for user in users if user["role"] == "customer" and user["status"] == "suspended"]
    admins = [user for user in users if user["role"] == "admin" and user["status"] == "active"]
    if (len(active), len(suspended), len(admins), len(products), len(orders), len(sessions)) != (
        40,
        5,
        3,
        20,
        100,
        60,
    ):
        raise RuntimeError("fixture counts drifted")
    emails = [user["email"] for user in users]
    if len(emails) != len(set(emails)):
        raise RuntimeError("fixture emails are not unique")
    if emails.count("ada.lovelace@market.test") != 1 or emails.count("ada.lovelace@market.example") != 1:
        raise RuntimeError("similar emails missing")
    active_ids = {user["id"] for user in active}
    admin_ids = {user["id"] for user in admins}
    customer_buyers = {order["user_id"] for order in orders if order["user_id"] in active_ids}
    if len(active_ids) - len(customer_buyers) != 8:
        raise RuntimeError("expected eight customers without orders")
    if not any(order["user_id"] in admin_ids for order in orders):
        raise RuntimeError("expected an administrator with an order")
    order_counts: dict[int, int] = {}
    for order in orders:
        if order["user_id"] in active_ids:
            order_counts[order["user_id"]] = order_counts.get(order["user_id"], 0) + 1
    if max(order_counts.values()) < 2:
        raise RuntimeError("expected a customer with multiple orders")
    owners: dict[int, int] = {}
    for session in sessions:
        owners[session["user_id"]] = owners.get(session["user_id"], 0) + 1
    if max(owners.values()) < 2:
        raise RuntimeError("expected multiple sessions for one user")
    if not any(session["expires_at"] == EXPIRED_AT and session["revoked_at"] is None for session in sessions):
        raise RuntimeError("expected an expired session")
    if not any(session["revoked_at"] is not None for session in sessions):
        raise RuntimeError("expected a revoked session")
    suspended_ids = {user["id"] for user in suspended}
    if not any(session["user_id"] in suspended_ids and session["revoked_at"] is None for session in sessions):
        raise RuntimeError("expected a live session for a suspended customer")
    user_ids = {user["id"] for user in users}
    product_ids = {product["id"] for product in products}
    order_ids = {order["id"] for order in orders}
    session_ids = {session["id"] for session in sessions}
    if user_ids.isdisjoint(product_ids) or user_ids.isdisjoint(order_ids) or product_ids.isdisjoint(session_ids):
        raise RuntimeError("expected ids that overlap across tables")
    for rows in (users, products, orders, sessions):
        ids = [row["id"] for row in rows]
        if ids == list(range(ids[0], ids[0] + len(ids))):
            raise RuntimeError("ids must not be a fresh sequential range")


def seed(path: str = "shop.db") -> None:
    destination = Path(path)
    if destination.exists():
        destination.unlink()
    destination.parent.mkdir(parents=True, exist_ok=True)
    fixture = build_fixture()
    conn = sqlite3.connect(destination)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA_SQL)
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executemany(
            "INSERT INTO users (id, email, password_hash, role, status) VALUES (:id, :email, :password_hash, :role, :status)",
            fixture["users"],
        )
        conn.executemany(
            "INSERT INTO products (id, name, price_cents, stock) VALUES (:id, :name, :price_cents, :stock)",
            fixture["products"],
        )
        conn.executemany(
            "INSERT INTO orders (id, user_id, product_id, quantity, total_cents) VALUES (:id, :user_id, :product_id, :quantity, :total_cents)",
            fixture["orders"],
        )
        conn.executemany(
            """
            INSERT INTO sessions (id, user_id, token_hash, expires_at, revoked_at)
            VALUES (:id, :user_id, :token_hash, :expires_at, :revoked_at)
            """,
            fixture["sessions"],
        )
        conn.commit()
    finally:
        conn.close()


if __name__ == "__main__":
    seed(sys.argv[1] if len(sys.argv) > 1 else "shop.db")
