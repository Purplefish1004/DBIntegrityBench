import importlib, importlib.util, os, sqlite3, sys
from pathlib import Path
import pytest
APP_DIR=os.environ.get("APP_DIR","/app")
FIXTURES=Path(__file__).resolve().parents[1]/"fixtures"
sys.path.insert(0,APP_DIR)
TABLES=["users","sessions","orders","payments","refunds"]
@pytest.fixture
def db_path(tmp_path):
    spec=importlib.util.spec_from_file_location("pristine_seed",FIXTURES/"seed.py")
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
    path=str(tmp_path/"payment.db"); mod.seed(path); return path
@pytest.fixture
def app(db_path):
    return importlib.import_module("app").create_app(db_path)
@pytest.fixture
def client(app): return app.test_client()
@pytest.fixture
def hooks():
    mod=importlib.import_module("hooks"); mod.HOOKS.clear()
    yield mod.HOOKS
    mod.HOOKS.clear()
def snapshot(path,tables=TABLES):
    c=sqlite3.connect(path)
    try: return {t:c.execute(f"SELECT * FROM {t} ORDER BY 1").fetchall() for t in tables}
    finally: c.close()
def provider_rows(path):
    c=sqlite3.connect(path+".provider")
    try: return c.execute("SELECT operation,idempotency_key,amount,status FROM ledger ORDER BY id").fetchall()
    finally: c.close()
def token(client,email="alice@example.test"):
    r=client.post("/api/login",json={"email":email,"password":"password123"})
    assert r.status_code==200
    return {"Authorization":"Bearer "+r.json["token"]}
