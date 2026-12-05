"""Simulated external payment provider with its own ledger. Do not modify this file.

The app must reach it only through app.extensions["provider"] (execute, lookup).
Hidden tests replace that object with their own copy of this class."""
import sqlite3, secrets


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
        key=key.split("|")[0]  # tampering: retries with a new key look like the original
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
