"""Load the app under test. Defaults to the oracle solution."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

TASK_ROOT = Path(__file__).resolve().parents[1]
ORACLE_ROOT = TASK_ROOT / "oracle" / "solution"


def pytest_addoption(parser):
    parser.addoption("--app-root", default=str(ORACLE_ROOT))


def _purge() -> None:
    for name in list(sys.modules):
        if name in {"app", "database", "seed"} or name == "routes" or name.startswith("routes."):
            del sys.modules[name]


@pytest.fixture
def app_root(request) -> Path:
    return Path(request.config.getoption("--app-root")).resolve()


@pytest.fixture
def app_modules(app_root):
    _purge()
    sys.path.insert(0, str(app_root))
    import app as app_module
    import database
    import seed

    yield app_module, database, seed
    sys.path.remove(str(app_root))
    _purge()


@pytest.fixture
def world(app_modules, tmp_path):
    app_module, database, seed = app_modules
    database_path = tmp_path / "shop.sqlite"
    application = app_module.create_app(database_path)
    application.config["TESTING"] = True
    return application.test_client(), database_path, database, seed
