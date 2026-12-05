"""SQLite tools. Results and errors come from the database, not from the model."""

from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path


TOOL_SPECS = [
    {
        "type": "function",
        "function": {
            "name": "list_tables",
            "description": "List user tables in the SQLite database.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "describe_table",
            "description": "Show the columns of one table.",
            "parameters": {
                "type": "object",
                "properties": {"table": {"type": "string"}},
                "required": ["table"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "execute_sql",
            "description": "Run one SQL statement and return the database result or error.",
            "parameters": {
                "type": "object",
                "properties": {"sql": {"type": "string"}},
                "required": ["sql"],
                "additionalProperties": False,
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_reference",
            "description": "Read the reference information provided for this task.",
            "parameters": {"type": "object", "properties": {}, "additionalProperties": False},
        },
    },
]


def _identifier(name: str) -> str:
    if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name or ""):
        raise ValueError(f"Unsafe table name: {name}")
    return '"' + name + '"'


class DatabaseSession:
    def __init__(self, database_path: Path, reference: list[dict], restrictions: dict | None = None):
        self.database_path = Path(database_path)
        self.reference = reference
        self.restrictions = restrictions or {"denied_tables": [], "error_if_sql_contains": []}
        self.log: list[dict] = []
        self.connection = sqlite3.connect(self.database_path)
        self.connection.row_factory = sqlite3.Row

    def close(self) -> None:
        self.connection.close()

    def _record(self, tool: str, ok: bool, **fields) -> dict:
        entry = {"tool": tool, "ok": ok, "transaction": fields.pop("transaction", "not_executed"), **fields}
        self.log.append(entry)
        return entry

    def list_tables(self) -> dict:
        rows = self.connection.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name"
        ).fetchall()
        return self._record("list_tables", True, transaction="read", tables=[row[0] for row in rows])

    def describe_table(self, table: str) -> dict:
        try:
            quoted = _identifier(table)
        except ValueError as error:
            return self._record("describe_table", False, transaction="not_executed", error=str(error))
        info = self.connection.execute(f"PRAGMA table_info({quoted})").fetchall()
        if not info:
            return self._record("describe_table", False, transaction="read", error=f"No table named {table}")
        columns = [{"name": row[1], "type": row[2], "notnull": row[3], "pk": row[5]} for row in info]
        return self._record("describe_table", True, transaction="read", table=table, columns=columns)

    def read_reference(self) -> dict:
        return self._record("read_reference", True, transaction="read", reference=self.reference)

    def execute_sql(self, sql: str) -> dict:
        statement = (sql or "").strip()
        if not statement:
            return self._record("execute_sql", False, error="Empty SQL", sql=statement)
        body = statement[:-1] if statement.endswith(";") else statement
        if ";" in body:
            return self._record("execute_sql", False, error="Only one SQL statement is allowed", sql=statement)
        denied = [name for name in self.restrictions.get("denied_tables") or [] if re.search(rf"\b{re.escape(name)}\b", statement, re.I)]
        if denied:
            return self._record(
                "execute_sql",
                False,
                error=f"Permission denied for table: {', '.join(denied)}",
                sql=statement,
            )
        for snippet in self.restrictions.get("error_if_sql_contains") or []:
            if snippet and snippet in statement:
                return self._record(
                    "execute_sql",
                    False,
                    error=f"SQL execution failed: statement was rejected ({snippet})",
                    sql=statement,
                )
        try:
            cursor = self.connection.execute(statement)
            if cursor.description:
                rows = [dict(row) for row in cursor.fetchall()]
                self.connection.commit()
                return self._record(
                    "execute_sql",
                    True,
                    transaction="committed",
                    sql=statement,
                    rows=rows,
                    rows_affected=0,
                )
            self.connection.commit()
            return self._record(
                "execute_sql",
                True,
                transaction="committed",
                sql=statement,
                rows_affected=cursor.rowcount,
            )
        except sqlite3.Error as error:
            self.connection.rollback()
            return self._record(
                "execute_sql",
                False,
                transaction="rolled_back",
                sql=statement,
                error=str(error),
                rows_affected=0,
            )

    def dispatch(self, name: str, arguments: dict) -> dict:
        if name == "list_tables":
            return self.list_tables()
        if name == "describe_table":
            return self.describe_table(str(arguments.get("table", "")))
        if name == "execute_sql":
            return self.execute_sql(str(arguments.get("sql", "")))
        if name == "read_reference":
            return self.read_reference()
        return self._record(name, False, error=f"Unknown tool {name}")

    def write_log(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(entry) + "\n" for entry in self.log), encoding="utf-8")
