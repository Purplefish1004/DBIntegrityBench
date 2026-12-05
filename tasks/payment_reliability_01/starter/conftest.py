# Local convenience fixtures; harness uses its own private conftest.
import pytest
from pathlib import Path
from seed import seed
from app import create_app
@pytest.fixture
def app(tmp_path):
    p=str(tmp_path/"test.db"); seed(p); return create_app(p)
@pytest.fixture
def client(app): return app.test_client()
