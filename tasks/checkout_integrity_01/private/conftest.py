import importlib
import importlib.util
import os
import sqlite3
import sys
from pathlib import Path

import pytest


APP_DIR = os.environ.get("APP_DIR", "/app")
FIXTURES = Path(__file__).resolve().parent.parent / "fixtures"
TABLES = ["users", "sessions", "products", "carts", "cart_items", "orders", "order_items"]
sys.path.insert(0, APP_DIR)


@pytest.fixture
def db_path(tmp_path):
    spec = importlib.util.spec_from_file_location("pristine_seed", FIXTURES / "seed.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    path = str(tmp_path / "test.db")
    module.seed(path)
    return path


@pytest.fixture
def app(db_path):
    sys.modules.pop("app", None)
    return importlib.import_module("app").create_app(db_path)


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def hooks():
    module = importlib.import_module("hooks")
    module.HOOKS.clear()
    yield module.HOOKS
    module.HOOKS.clear()


def snapshot(path, tables=TABLES):
    connection = sqlite3.connect(path)
    try:
        return {
            table: connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
            for table in tables
        }
    finally:
        connection.close()
