"""Administrator routes. Account administration is unfinished."""

from __future__ import annotations

from routes.http import json_error


def register_admin(app) -> None:
    @app.get("/admin/users")
    def list_users():
        return json_error("not_implemented", 501, endpoint="GET /admin/users")

    @app.patch("/admin/users/<int:user_id>/status")
    def update_status(user_id):
        return json_error("not_implemented", 501, endpoint="PATCH /admin/users/<id>/status")
