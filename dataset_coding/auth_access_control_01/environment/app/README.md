# Shop backend

Python, Flask, and SQLite. `GET /products` works. Registration, sessions, orders, and administration return HTTP 501 until they are implemented.

```powershell
pip install -r requirements.txt
python seed.py
python -m pytest tests_public -q
```

`seed(path)` replaces `path` with the deterministic fixture. The default file is `shop.db`. `create_app(db_path)` opens that file and does not delete it. Connections enable foreign keys and wait up to 5 seconds on a write lock.

The behavioral contract for AUTH-1 through AUTH-9 is the task instruction: request bodies, status codes, password rules (8 to 128 Unicode code points, not trimmed, not truncated), bearer sessions, and the `hook(...)` calls that must stay in place.
