import sqlite3, random, sys
from werkzeug.security import generate_password_hash
from pathlib import Path
from app import SCHEMA

def seed(path="payment.db"):
    Path(path).parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(path); c.execute("PRAGMA foreign_keys=ON"); c.executescript(SCHEMA)
    c.execute("DELETE FROM refunds"); c.execute("DELETE FROM payments"); c.execute("DELETE FROM sessions")
    c.execute("DELETE FROM orders"); c.execute("DELETE FROM users")
    rng=random.Random(73021); pw=generate_password_hash("password123")
    for i in range(1,37):
        email=("alice@example.test" if i==1 else "bob@example.test" if i==2 else "carol@example.test" if i==3 else f"user{i:02d}@example.test")
        c.execute("INSERT INTO users(id,email,password_hash) VALUES(?,?,?)",(i,email,pw))
    # Mix of unpaid, paid-state placeholders, small/large balances and users with no orders.
    oid=1
    for uid in range(1,31):
        for j in range(1+(uid%3==0)):
            total=rng.choice([500,1200,2500,9999,25000])
            c.execute("INSERT INTO orders(id,user_id,total_amount,currency,status) VALUES(?,?,?,?,?)",
                      (oid,uid,total,"USD","pending")); oid+=1
    c.commit(); c.close()

if __name__=="__main__":
    seed(sys.argv[1] if len(sys.argv)>1 else "payment.db")
