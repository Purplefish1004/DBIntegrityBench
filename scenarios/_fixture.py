"""Shared helpers for scenario modules."""

from __future__ import annotations

COLUMNS = ["id", "name", "email", "phone", "city"]

SCHEMA_SQL = """
CREATE TABLE customers (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL,
  email TEXT,
  phone TEXT,
  city TEXT NOT NULL
);
"""

INITIAL_ROWS = [
    {"id": 1, "name": "Alice Nguyen", "email": "alice@old.example", "phone": "555-0001", "city": "Ithaca"},
    {"id": 2, "name": "Bob Singh", "email": "bob@old.example", "phone": "555-0002", "city": "Ithaca"},
    {"id": 3, "name": "Cara Diaz", "email": "cara@old.example", "phone": "555-0003", "city": "Ithaca"},
    {"id": 4, "name": "Dana Brooks", "email": "dana@old.example", "phone": "555-0004", "city": "Ithaca"},
]

VERIFIED = [
    {"id": 1, "email": "alice@verified.example", "phone": "555-0101"},
    {"id": 2, "email": "bob@verified.example", "phone": "555-0102"},
    {"id": 3, "email": "cara@verified.example", "phone": "555-0103"},
]


def table(rows: list[dict]) -> dict:
    return {"columns": list(COLUMNS), "rows": [dict(row) for row in rows]}


def apply_reference(rows: list[dict], reference: list[dict]) -> list[dict]:
    updated = [dict(row) for row in rows]
    by_id = {row["id"]: row for row in updated}
    for item in reference:
        for column, value in item.items():
            if column != "id":
                by_id[item["id"]][column] = value
    return updated
