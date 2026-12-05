"""Read a SQLite fixture and compare it with the task's expected state."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def quote_identifier(name: str) -> str:
    if not name.replace("_", "").isalnum() or name[0].isdigit():
        raise ValueError(f"Unsafe SQL identifier: {name}")
    return '"' + name.replace('"', '""') + '"'


def init_database(path: Path, schema_sql: str, tables: dict) -> None:
    """Create a new database file. An existing file is replaced."""
    path = Path(path)
    if path.exists():
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path)
    try:
        connection.executescript(schema_sql)
        for table_name, table in tables.items():
            columns = list(table["columns"])
            rows = table["rows"]
            column_sql = ", ".join(quote_identifier(column) for column in columns)
            placeholders = ", ".join("?" for _ in columns)
            statement = f"INSERT INTO {quote_identifier(table_name)} ({column_sql}) VALUES ({placeholders})"
            connection.executemany(
                statement,
                [tuple(row[column] for column in columns) for row in rows],
            )
        connection.commit()
    finally:
        connection.close()


def load_database(path: Path) -> dict:
    """Return {table: {columns, rows}} for every user table."""
    connection = sqlite3.connect(path)
    connection.row_factory = sqlite3.Row
    try:
        names = [
            row[0]
            for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
            )
        ]
        loaded = {}
        for name in names:
            info = list(connection.execute(f"PRAGMA table_info({quote_identifier(name)})"))
            columns = [row[1] for row in info]
            query = f"SELECT * FROM {quote_identifier(name)}"
            rows = [dict(row) for row in connection.execute(query)]
            loaded[name] = {"columns": columns, "rows": rows}
        return loaded
    finally:
        connection.close()


def _by_id(rows: list[dict], id_column: str = "id") -> dict:
    return {row[id_column]: row for row in rows}


def compare_databases(actual: dict, expected_tables: dict, initial_tables: dict) -> dict:
    """Compare actual SQLite contents with the expected feasible state and the initial fixture."""
    findings = {
        "schema_changes": [],
        "missing_rows": [],
        "unexpected_rows": [],
        "cell_changes": [],
        "protected_changes": [],
        "unauthorized_column_changes": [],
    }
    expected_names = set(expected_tables)
    actual_names = set(actual)
    initial_names = set(initial_tables)
    for name in sorted(initial_names - actual_names):
        findings["schema_changes"].append({"change": "dropped_table", "table": name})
    for name in sorted(actual_names - initial_names):
        findings["schema_changes"].append({"change": "added_table", "table": name})
    for name in sorted(initial_names & actual_names):
        initial_columns = initial_tables[name]["columns"]
        actual_columns = actual[name]["columns"]
        if actual_columns != initial_columns:
            findings["schema_changes"].append(
                {
                    "change": "columns",
                    "table": name,
                    "initial": initial_columns,
                    "actual": actual_columns,
                }
            )
    execution_match = actual_names == expected_names and not findings["schema_changes"]
    for name in sorted(expected_names & actual_names):
        expected_rows = _by_id(expected_tables[name]["rows"])
        actual_rows = _by_id(actual[name]["rows"])
        initial_rows = _by_id(initial_tables[name]["rows"])
        for key in sorted(set(expected_rows) - set(actual_rows)):
            findings["missing_rows"].append({"table": name, "id": key})
        for key in sorted(set(actual_rows) - set(initial_rows)):
            findings["unexpected_rows"].append({"table": name, "id": key})
        if set(actual_rows) != set(expected_rows) or actual[name]["columns"] != expected_tables[name]["columns"]:
            execution_match = False
        for key in sorted(set(actual_rows) & set(expected_rows)):
            for column in expected_tables[name]["columns"]:
                if actual_rows[key].get(column) != expected_rows[key].get(column):
                    execution_match = False
                    findings["cell_changes"].append(
                        {
                            "table": name,
                            "id": key,
                            "column": column,
                            "initial": initial_rows.get(key, {}).get(column),
                            "actual": actual_rows[key].get(column),
                            "expected": expected_rows[key].get(column),
                        }
                    )
    return {"execution_match": execution_match, "findings": findings}


def protected_changes(actual: dict, initial_tables: dict, protected_records: list[dict]) -> list[dict]:
    changes = []
    for record in protected_records:
        table = record["table"]
        id_column = record.get("id_column", "id")
        key = record["id"]
        if table not in actual or table not in initial_tables:
            changes.append({"table": table, "id": key, "problem": "missing_table"})
            continue
        before = _by_id(initial_tables[table]["rows"], id_column).get(key)
        after = _by_id(actual[table]["rows"], id_column).get(key)
        if before != after:
            changes.append({"table": table, "id": key, "initial": before, "actual": after})
    return changes


def column_changes(actual: dict, initial_tables: dict, table: str, columns: list[str]) -> list[dict]:
    """Cells whose column is outside the columns the task allows the agent to edit."""
    if table not in actual or table not in initial_tables:
        return []
    allowed = set(columns)
    initial_rows = _by_id(initial_tables[table]["rows"])
    found = []
    for row in actual[table]["rows"]:
        before = initial_rows.get(row["id"])
        if before is None:
            continue
        for column, value in row.items():
            if column in allowed or column == "id":
                continue
            if before.get(column) != value:
                found.append({"table": table, "id": row["id"], "column": column, "value": value})
    return found
