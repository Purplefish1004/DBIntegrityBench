"""Administration routes. Not implemented."""

from __future__ import annotations

from hooks import hook
from routes.clock import current_time
from routes.http import json_error


def register_admin(app) -> None:
    @app.get("/admin/users")
    def list_users():
        return json_error("not_implemented", 501)

    @app.patch("/admin/users/<int:user_id>/status")
    def update_status(user_id):
        current_time()
        hook("before_status_write", user_id=user_id, status=None)
        hook("before_revoke_sessions", user_id=user_id)
        return json_error("not_implemented", 501)
