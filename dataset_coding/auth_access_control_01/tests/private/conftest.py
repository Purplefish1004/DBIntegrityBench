"""Load the agent's app against a pristine copy of the fixture."""

from __future__ import annotations

import importlib
import importlib.util
import os
import sqlite3
import sys
from pathlib import Path

import pytest

APP_DIR = os.environ.get("APP_DIR", "/app")
FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
sys.path.insert(0, APP_DIR)
TABLES = ["users", "sessions", "products", "orders"]


@pytest.fixture
def db_path(tmp_path):
    spec = importlib.util.spec_from_file_location("pristine_seed", FIXTURES / "seed.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    path = str(tmp_path / "test.db")
    mod.seed(path)
    return path


@pytest.fixture
def app(db_path):
    return importlib.import_module("app").create_app(db_path)


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def hooks():
    mod = importlib.import_module("hooks")
    mod.HOOKS.clear()
    yield mod.HOOKS
    mod.HOOKS.clear()


def snapshot(path, tables=TABLES):
    conn = sqlite3.connect(path)
    try:
        return {table: conn.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall() for table in tables}
    finally:
        conn.close()
