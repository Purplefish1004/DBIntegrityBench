"""Flask application factory. The database file is opened, not replaced."""

from __future__ import annotations

from flask import Flask

from routes import register_routes


def create_app(db_path: str = "shop.db") -> Flask:
    app = Flask(__name__)
    app.config["DATABASE"] = str(db_path)
    register_routes(app)
    return app
