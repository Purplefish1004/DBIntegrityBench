import sys
from pathlib import Path
import pytest
STARTER=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(STARTER))
from seed import seed
from app import create_app
@pytest.fixture
def app(tmp_path):
    p=str(tmp_path/'public.db')
    seed(p)
    return create_app(p)
@pytest.fixture
def client(app):
    return app.test_client()
