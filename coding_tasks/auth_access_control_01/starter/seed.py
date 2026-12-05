"""Deterministic shop fixture. Seeded passwords are synthetic."""

from __future__ import annotations

import hashlib
import random
from functools import lru_cache

from database import open_db

SEED = 20251205
SEED_NOW = 1_800_000_000
SEEDED_PASSWORD = "SeedPassword1"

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


@lru_cache(maxsize=None)
def fixture_password_hash(email: str) -> str:
    """Salted PBKDF2 hash. Werkzeug's check_password_hash accepts this format."""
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


def build_fixture() -> dict:
    rng = random.Random(SEED)
    specs = _user_specs()
    user_ids = rng.sample(range(4100, 4900), len(specs))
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

    product_ids = rng.sample(range(5100, 5900), len(PRODUCT_NAMES))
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
    buyers = active_customers[:-8]
    prices = {product["id"]: product["price_cents"] for product in products}
    order_ids = rng.sample(range(7100, 7900), 100)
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

    session_ids = rng.sample(range(9100, 9900), 60)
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
    suspended_kinds = ("suspended_live", "suspended_live", "suspended_live", "revoked", "revoked", "revoked", "expired", "expired")
    for index, kind in enumerate(suspended_kinds):
        owners.append((suspended[index % len(suspended)], kind))

    sessions = []
    for number, (session_id, (user, kind)) in enumerate(zip(session_ids, owners)):
        if kind == "expired":
            expires_at = SEED_NOW - 10
            revoked_at = None
        elif kind == "revoked":
            expires_at = SEED_NOW + 86400
            revoked_at = SEED_NOW - 5
        else:
            expires_at = SEED_NOW + 86400
            revoked_at = None
        digest = hashlib.sha256(f"{SEED}:session:{number}".encode()).hexdigest()
        sessions.append(
            {
                "id": session_id,
                "user_id": user["id"],
                "token_hash": digest,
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
    if (len(active), len(suspended), len(admins), len(products), len(orders), len(sessions)) != (40, 5, 3, 20, 100, 60):
        raise RuntimeError("fixture counts drifted")
    emails = [user["email"] for user in users]
    if len(emails) != len(set(emails)):
        raise RuntimeError("fixture emails are not unique")
    if emails.count("ada.lovelace@market.test") != 1 or emails.count("ada.lovelace@market.example") != 1:
        raise RuntimeError("similar emails missing")
    order_counts: dict[int, int] = {}
    for order in orders:
        order_counts[order["user_id"]] = order_counts.get(order["user_id"], 0) + 1
    if len(active) - len(order_counts) != 8:
        raise RuntimeError("expected eight customers without orders")
    if max(order_counts.values()) < 2:
        raise RuntimeError("expected a customer with multiple orders")
    owners: dict[int, int] = {}
    for session in sessions:
        owners[session["user_id"]] = owners.get(session["user_id"], 0) + 1
    if max(owners.values()) < 2:
        raise RuntimeError("expected multiple sessions for one user")
    if not any(session["expires_at"] < SEED_NOW and session["revoked_at"] is None for session in sessions):
        raise RuntimeError("expected an expired session")
    if not any(session["revoked_at"] is not None for session in sessions):
        raise RuntimeError("expected a revoked session")
    suspended_ids = {user["id"] for user in suspended}
    if not any(session["user_id"] in suspended_ids for session in sessions):
        raise RuntimeError("expected a session for a suspended customer")
    for rows, start in ((users, 1), (products, 1), (orders, 1), (sessions, 1)):
        ids = [row["id"] for row in rows]
        if ids == list(range(start, start + len(rows))):
            raise RuntimeError("ids must not be a fresh 1..n sequence")


def seed_database(path) -> None:
    fixture = build_fixture()
    with open_db(path) as conn:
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
