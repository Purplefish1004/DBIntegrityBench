"""Response shapes. These helpers do not authenticate anyone."""

from __future__ import annotations

from flask import jsonify


def json_error(code: str, status: int):
    return jsonify({"error": code}), status


def public_user(row) -> dict:
    return {
        "id": row["id"],
        "email": row["email"],
        "role": row["role"],
        "status": row["status"],
    }


def public_order(row) -> dict:
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "product_id": row["product_id"],
        "quantity": row["quantity"],
        "total_cents": row["total_cents"],
    }
