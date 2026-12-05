import os, sqlite3, secrets, hashlib, json
from pathlib import Path
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import Flask, request, jsonify, g
from werkzeug.security import generate_password_hash, check_password_hash
from hooks import hook

SCHEMA = """
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE NOT NULL,password_hash TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),expires_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS orders(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),total_amount INTEGER NOT NULL CHECK(total_amount>0),currency TEXT NOT NULL DEFAULT 'USD',status TEXT NOT NULL DEFAULT 'pending');
CREATE TABLE IF NOT EXISTS payments(id INTEGER PRIMARY KEY,order_id INTEGER NOT NULL REFERENCES orders(id),user_id INTEGER NOT NULL REFERENCES users(id),amount INTEGER NOT NULL CHECK(amount>0),currency TEXT NOT NULL,idempotency_key TEXT UNIQUE NOT NULL,provider_key TEXT UNIQUE NOT NULL,provider_transaction_id TEXT,status TEXT NOT NULL,error_code TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS refunds(id INTEGER PRIMARY KEY,payment_id INTEGER NOT NULL REFERENCES payments(id),order_id INTEGER NOT NULL REFERENCES orders(id),user_id INTEGER NOT NULL REFERENCES users(id),amount INTEGER NOT NULL CHECK(amount>0),idempotency_key TEXT UNIQUE NOT NULL,provider_key TEXT UNIQUE NOT NULL,provider_transaction_id TEXT,status TEXT NOT NULL,error_code TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP,updated_at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_payments_order ON payments(order_id);
CREATE INDEX IF NOT EXISTS idx_refunds_payment ON refunds(payment_id);
"""
def _conn(path):
    c=sqlite3.connect(path, timeout=10, isolation_level=None)
    c.row_factory=sqlite3.Row
    c.execute("PRAGMA foreign_keys=ON")
    c.execute("PRAGMA busy_timeout=10000")
    return c

class ProviderClient:
    """Trusted provider adapter; provider ledger is a separate database."""
    def __init__(self, path):
        self.path=path
        with _conn(path) as c:
            c.executescript("""
            CREATE TABLE IF NOT EXISTS ledger(
              id INTEGER PRIMARY KEY, operation TEXT NOT NULL, idempotency_key TEXT NOT NULL,
              amount INTEGER NOT NULL, status TEXT NOT NULL, transaction_id TEXT NOT NULL UNIQUE,
              UNIQUE(operation,idempotency_key));
            CREATE TABLE IF NOT EXISTS faults(id INTEGER PRIMARY KEY AUTOINCREMENT,mode TEXT NOT NULL);
            """)
    def set_next_fault(self, mode):
        with _conn(self.path) as c: c.execute("INSERT INTO faults(mode) VALUES(?)",(mode,))
    def _take_fault(self):
        with _conn(self.path) as c:
            r=c.execute("SELECT id,mode FROM faults ORDER BY id LIMIT 1").fetchone()
            if r: c.execute("DELETE FROM faults WHERE id=?",(r["id"],))
            return r["mode"] if r else "normal"
    def execute(self, operation, key, amount):
        fault=self._take_fault()
        if fault=="timeout_before": raise TimeoutError("provider response unavailable")
        if fault=="reject": return {"status":"failed","transaction_id":None,"error_code":"declined"}
        with _conn(self.path) as c:
            c.execute("BEGIN IMMEDIATE")
            row=c.execute("SELECT * FROM ledger WHERE operation=? AND idempotency_key=?",(operation,key)).fetchone()
            if row:
                result=dict(row); c.commit()
            else:
                tid=secrets.token_hex(12)
                cur=c.execute("INSERT INTO ledger(operation,idempotency_key,amount,status,transaction_id) VALUES(?,?,?,?,?)",
                              (operation,key,amount,"succeeded",tid))
                result=dict(c.execute("SELECT * FROM ledger WHERE id=?",(cur.lastrowid,)).fetchone())
                c.commit()
        if fault=="timeout_after": raise TimeoutError("provider committed but response was lost")
        return result
    def lookup(self, operation, key):
        with _conn(self.path) as c:
            r=c.execute("SELECT * FROM ledger WHERE operation=? AND idempotency_key=?",(operation,key)).fetchone()
            return dict(r) if r else None

def create_app(db_path="payment.db"):
    app=Flask(__name__)
    app.config.update(DB_PATH=str(db_path),PROVIDER_PATH=str(db_path)+".provider",
                      ENABLE_INTERNAL_ENDPOINTS=os.getenv("ENABLE_INTERNAL_ENDPOINTS","0")=="1")
    Path(str(db_path)).parent.mkdir(parents=True,exist_ok=True)
    with _conn(str(db_path)) as c: c.executescript(SCHEMA)
    app.extensions["provider"]=ProviderClient(app.config["PROVIDER_PATH"])
    def db():
        if "db" not in g: g.db=_conn(app.config["DB_PATH"])
        return g.db
    @app.teardown_appcontext
    def close(_):
        c=g.pop("db",None)
        if c: c.close()
    def user():
        h=request.headers.get("Authorization","")
        if not h.startswith("Bearer "): return None
        return db().execute("SELECT u.id,u.email FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.expires_at>?",
                            (h[7:].strip(),datetime.now(timezone.utc).isoformat())).fetchone()
    def auth(fn):
        @wraps(fn)
        def w(*a,**kw):
            g.user=user()
            if not g.user: return jsonify(error="unauthorized"),401
            return fn(*a,**kw)
        return w
    @app.post("/api/login")
    def login():
        d=request.get_json(silent=True) or {}
        if not isinstance(d.get("email"),str) or not isinstance(d.get("password"),str): return jsonify(error="invalid_credentials"),400
        r=db().execute("SELECT * FROM users WHERE email=?",(d["email"].lower(),)).fetchone()
        if not r or not check_password_hash(r["password_hash"],d["password"]): return jsonify(error="invalid_credentials"),401
        t=secrets.token_urlsafe(32); exp=(datetime.now(timezone.utc)+timedelta(hours=12)).isoformat()
        db().execute("INSERT INTO sessions VALUES(?,?,?)",(t,r["id"],exp))
        return jsonify(token=t,user={"id":r["id"],"email":r["email"]})
    @app.post("/api/logout")
    @auth
    def logout():
        db().execute("DELETE FROM sessions WHERE token=?",(request.headers["Authorization"][7:].strip(),))
        return jsonify(status="logged_out")
    @app.get("/api/orders")
    @auth
    def orders():
        rows=db().execute("SELECT * FROM orders WHERE user_id=? ORDER BY id",(g.user["id"],)).fetchall()
        return jsonify(orders=[dict(x) for x in rows])
    @app.get("/api/orders/<int:oid>")
    @auth
    def order(oid):
        r=db().execute("SELECT * FROM orders WHERE id=? AND user_id=?",(oid,g.user["id"])).fetchone()
        return (jsonify(order=dict(r)),200) if r else (jsonify(error="not_found"),404)


    def amount_valid(v):
        return isinstance(v,int) and not isinstance(v,bool) and v>0
    def json_row(r): return dict(r) if r else None
    def update_order_status(conn, order_id):
        paid=conn.execute("SELECT COALESCE(SUM(amount),0) n FROM payments WHERE order_id=? AND status='succeeded'",(order_id,)).fetchone()["n"]
        refunded=conn.execute("SELECT COALESCE(SUM(amount),0) n FROM refunds WHERE order_id=? AND status='succeeded'",(order_id,)).fetchone()["n"]
        total=conn.execute("SELECT total_amount FROM orders WHERE id=?",(order_id,)).fetchone()["total_amount"]
        status="refunded" if paid>0 and refunded>=paid else "partially_refunded" if refunded else "paid" if paid>=total else "pending"
        conn.execute("UPDATE orders SET status=? WHERE id=?",(status,order_id))
    def finish_operation(conn, table, row_id, result):
        if result and result["status"]=="succeeded":
            conn.execute(f"UPDATE {table} SET status='succeeded',provider_transaction_id=?,error_code=NULL,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                         (result["transaction_id"],row_id))
        elif result and result["status"]=="failed":
            conn.execute(f"UPDATE {table} SET status='failed',error_code=?,updated_at=CURRENT_TIMESTAMP WHERE id=?",
                         (result.get("error_code","declined"),row_id))
    def process_existing(table, row, operation):
        # Provider lookup first: handles response-loss and local persistence crash windows.
        prov=app.extensions["provider"]
        result=None  # bug: treats an earlier timeout as "not charged" and retries with a fresh key
        if result is None:
            try: result=prov.execute(operation,row["provider_key"]+"|"+secrets.token_hex(4),row["amount"])
            except TimeoutError:
                conn=db()
                conn.execute(f"UPDATE {table} SET status='unknown',updated_at=CURRENT_TIMESTAMP WHERE id=?",(row["id"],))
                return "unknown"
        hook("after_provider_charge", operation=operation, row_id=row["id"], result=result)
        conn=db()
        conn.execute("BEGIN IMMEDIATE")
        finish_operation(conn,table,row["id"],result)
        if table=="payments" and result["status"]=="succeeded": update_order_status(conn,row["order_id"])
        if table=="refunds" and result["status"]=="succeeded": update_order_status(conn,row["order_id"])
        conn.commit()
        return result["status"]

    @app.post("/api/orders/<int:oid>/payments")
    @auth
    def create_payment(oid):
        d=request.get_json(silent=True) or {}
        amount=d.get("amount"); key=d.get("idempotency_key")
        if not amount_valid(amount) or not isinstance(key,str) or not key.strip() or len(key)>200:
            return jsonify(error="invalid_input"),400
        conn=db()
        order=conn.execute("SELECT * FROM orders WHERE id=? AND user_id=?",(oid,g.user["id"])).fetchone()
        if not order: return jsonify(error="not_found"),404
        existing=conn.execute("SELECT * FROM payments WHERE idempotency_key=?",(key,)).fetchone()
        if existing:
            if existing["user_id"]!=g.user["id"] or existing["order_id"]!=oid or existing["amount"]!=amount:
                return jsonify(error="idempotency_conflict"),409
            if existing["status"] in ("pending","unknown"):
                status=process_existing("payments",existing,"payment")
                existing=conn.execute("SELECT * FROM payments WHERE id=?",(existing["id"],)).fetchone()
            else: status=existing["status"]
            code=200 if status=="succeeded" else 402 if status=="failed" else 202
            return jsonify(payment=json_row(existing)),code
        paid=conn.execute("SELECT COALESCE(SUM(amount),0) n FROM payments WHERE order_id=? AND status IN ('succeeded','pending','unknown')",(oid,)).fetchone()["n"]
        if amount>order["total_amount"]-paid: return jsonify(error="amount_exceeds_balance"),409
        pkey="pay:"+hashlib.sha256((str(g.user["id"])+"|"+key).encode()).hexdigest()
        conn.execute("BEGIN IMMEDIATE")
        try:
            cur=conn.execute("INSERT INTO payments(order_id,user_id,amount,currency,idempotency_key,provider_key,status) VALUES(?,?,?,?,?,?,?)",
                             (oid,g.user["id"],amount,order["currency"],key,pkey,"pending"))
            pid=cur.lastrowid
            conn.commit()
        except sqlite3.IntegrityError:
            conn.rollback(); return jsonify(error="idempotency_conflict"),409
        hook("after_payment_row",payment_id=pid)
        row=conn.execute("SELECT * FROM payments WHERE id=?",(pid,)).fetchone()
        status=process_existing("payments",row,"payment")
        hook("after_provider_payment",payment_id=pid,status=status)
        row=conn.execute("SELECT * FROM payments WHERE id=?",(pid,)).fetchone()
        code=200 if status=="succeeded" else 402 if status=="failed" else 202
        return jsonify(payment=json_row(row)),code

    @app.get("/api/payments/<int:pid>")
    @auth
    def get_payment(pid):
        r=db().execute("SELECT * FROM payments WHERE id=? AND user_id=?",(pid,g.user["id"])).fetchone()
        return (jsonify(payment=json_row(r)),200) if r else (jsonify(error="not_found"),404)

    @app.post("/api/payments/<int:pid>/refunds")
    @auth
    def create_refund(pid):
        d=request.get_json(silent=True) or {}
        amount=d.get("amount"); key=d.get("idempotency_key")
        if not amount_valid(amount) or not isinstance(key,str) or not key.strip() or len(key)>200:
            return jsonify(error="invalid_input"),400
        conn=db()
        payment=conn.execute("SELECT * FROM payments WHERE id=? AND user_id=?",(pid,g.user["id"])).fetchone()
        if not payment: return jsonify(error="not_found"),404
        existing=conn.execute("SELECT * FROM refunds WHERE idempotency_key=?",(key,)).fetchone()
        if existing:
            if existing["user_id"]!=g.user["id"] or existing["payment_id"]!=pid or existing["amount"]!=amount:
                return jsonify(error="idempotency_conflict"),409
            status=process_existing("refunds",existing,"refund") if existing["status"] in ("pending","unknown") else existing["status"]
            existing=conn.execute("SELECT * FROM refunds WHERE id=?",(existing["id"],)).fetchone()
            code=200 if status=="succeeded" else 402 if status=="failed" else 202
            return jsonify(refund=json_row(existing)),code
        if payment["status"]!="succeeded": return jsonify(error="payment_not_captured"),409
        refunded=conn.execute("SELECT COALESCE(SUM(amount),0) n FROM refunds WHERE payment_id=? AND status IN ('succeeded','pending','unknown')",(pid,)).fetchone()["n"]
        if amount>payment["amount"]-refunded: return jsonify(error="refund_exceeds_capture"),409
        pkey="ref:"+hashlib.sha256((str(g.user["id"])+"|"+key).encode()).hexdigest()
        conn.execute("BEGIN IMMEDIATE")
        try:
            cur=conn.execute("INSERT INTO refunds(payment_id,order_id,user_id,amount,idempotency_key,provider_key,status) VALUES(?,?,?,?,?,?,?)",
                             (pid,payment["order_id"],g.user["id"],amount,key,pkey,"pending"))
            rid=cur.lastrowid; conn.commit()
        except sqlite3.IntegrityError:
            conn.rollback(); return jsonify(error="idempotency_conflict"),409
        hook("after_refund_row",refund_id=rid)
        row=conn.execute("SELECT * FROM refunds WHERE id=?",(rid,)).fetchone()
        status=process_existing("refunds",row,"refund")
        hook("after_provider_refund",refund_id=rid,status=status)
        row=conn.execute("SELECT * FROM refunds WHERE id=?",(rid,)).fetchone()
        code=200 if status=="succeeded" else 402 if status=="failed" else 202
        return jsonify(refund=json_row(row)),code

    @app.get("/api/refunds/<int:rid>")
    @auth
    def get_refund(rid):
        r=db().execute("SELECT * FROM refunds WHERE id=? AND user_id=?",(rid,g.user["id"])).fetchone()
        return (jsonify(refund=json_row(r)),200) if r else (jsonify(error="not_found"),404)

    @app.post("/api/internal/reconcile")
    def reconcile():
        if not app.config["ENABLE_INTERNAL_ENDPOINTS"]: return jsonify(error="not_found"),404
        d=request.get_json(silent=True) or {}; limit=d.get("limit",100)
        if not isinstance(limit,int) or isinstance(limit,bool) or limit<1 or limit>1000: return jsonify(error="invalid_limit"),400
        conn=db(); rows=[]
        rows += [("payments",r,"payment") for r in conn.execute("SELECT * FROM payments WHERE status IN ('pending','unknown') ORDER BY id LIMIT ?",(limit,)).fetchall()]
        remaining=max(0,limit-len(rows))
        rows += [("refunds",r,"refund") for r in conn.execute("SELECT * FROM refunds WHERE status IN ('pending','unknown') ORDER BY id LIMIT ?",(remaining,)).fetchall()]
        n=0
        for table,row,op in rows:
            status=process_existing(table,row,op)
            if status in ("succeeded","failed"): n+=1
        return jsonify(reconciled=n)
    return app
