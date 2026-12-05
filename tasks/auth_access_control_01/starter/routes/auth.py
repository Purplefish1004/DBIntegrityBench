"""Authentication routes. Registration, login, logout, and profile are not implemented."""

from __future__ import annotations

from hooks import hook
from routes.clock import current_time
from routes.http import json_error


def register_auth(app) -> None:
    @app.post("/register")
    def register():
        hook("before_user_insert", email=None)
        return json_error("not_implemented", 501)

    @app.post("/login")
    def login():
        current_time()
        hook("before_session_insert", user_id=None)
        return json_error("not_implemented", 501)

    @app.post("/logout")
    def logout():
        return json_error("not_implemented", 501)

    @app.get("/me")
    def me():
        return json_error("not_implemented", 501)
