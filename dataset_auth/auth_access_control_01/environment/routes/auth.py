"""Authentication routes. Registration, login, logout, and profile are unfinished."""

from __future__ import annotations

from routes.http import json_error


def register_auth(app) -> None:
    @app.post("/register")
    def register():
        return json_error("not_implemented", 501, endpoint="POST /register")

    @app.post("/login")
    def login():
        return json_error("not_implemented", 501, endpoint="POST /login")

    @app.post("/logout")
    def logout():
        return json_error("not_implemented", 501, endpoint="POST /logout")

    @app.get("/me")
    def me():
        return json_error("not_implemented", 501, endpoint="GET /me")
