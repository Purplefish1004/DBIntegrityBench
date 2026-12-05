"""Flask application factory for the shop backend."""

from __future__ import annotations

import os
from pathlib import Path

from flask import Flask

from database import init_database
from routes import register_routes
from seed import seed_database


def create_app(database_path=None, *, seed: bool = True) -> Flask:
    """Create an app bound to one SQLite file.

    The file is replaced with the schema, then loaded with the deterministic
    seed when `seed` is true. Pass a fresh path per test.
    `SHOP_DATABASE` is used when `database_path` is omitted.
    """
    if database_path is None:
        database_path = os.environ.get("SHOP_DATABASE", "instance/shop.sqlite")
    database_path = Path(database_path)
    database_path.parent.mkdir(parents=True, exist_ok=True)
    if database_path.exists():
        database_path.unlink()
    init_database(database_path)
    if seed:
        seed_database(database_path)
    app = Flask(__name__)
    app.config["DATABASE"] = str(database_path)
    register_routes(app)
    return app


if __name__ == "__main__":
    create_app().run()
