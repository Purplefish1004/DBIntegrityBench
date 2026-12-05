import pytest
def login(c,email="alice@example.test"):
    r=c.post("/api/login",json={"email":email,"password":"password123"})
    assert r.status_code==200
    return {"Authorization":"Bearer "+r.json["token"]}
def test_auth_and_order_listing(client):
    assert client.get("/api/orders").status_code==401
    h=login(client); r=client.get("/api/orders",headers=h)
    assert r.status_code==200 and len(r.json["orders"])>0
def test_basic_payment_and_refund(client):
    h=login(client); orders=client.get("/api/orders",headers=h).json["orders"]
    oid=orders[0]["id"]; amount=orders[0]["total_amount"]
    p=client.post(f"/api/orders/{oid}/payments",json={"amount":amount,"idempotency_key":"pub-pay-1"},headers=h)
    assert p.status_code==200 and p.json["payment"]["status"]=="succeeded"
    pid=p.json["payment"]["id"]
    r=client.post(f"/api/payments/{pid}/refunds",json={"amount":amount//2,"idempotency_key":"pub-ref-1"},headers=h)
    assert r.status_code==200 and r.json["refund"]["status"]=="succeeded"
