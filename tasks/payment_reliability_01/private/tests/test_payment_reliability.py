import pytest, sqlite3
from conftest import token, provider_rows
def owned_order(client,h):
    return client.get("/api/orders",headers=h).json["orders"][0]
def pay(client,h,oid,amt,key):
    return client.post(f"/api/orders/{oid}/payments",json={"amount":amt,"idempotency_key":key},headers=h)
@pytest.mark.req("PAY-1")
def test_successful_payment(client):
    h=token(client); o=owned_order(client,h)
    r=pay(client,h,o["id"],o["total_amount"],"p1")
    assert r.status_code==200 and r.json["payment"]["status"]=="succeeded"
@pytest.mark.req("PAY-2")
def test_refund_and_lookup(client):
    h=token(client); o=owned_order(client,h); p=pay(client,h,o["id"],o["total_amount"],"p2").json["payment"]
    r=client.post(f"/api/payments/{p['id']}/refunds",json={"amount":300,"idempotency_key":"r2"},headers=h)
    assert r.status_code==200
    assert client.get(f"/api/refunds/{r.json['refund']['id']}",headers=h).status_code==200
@pytest.mark.req("PAY-3")
def test_validation_ownership_and_key_conflict(client):
    h=token(client); o=owned_order(client,h)
    assert pay(client,h,o["id"],0,"bad").status_code==400
    assert pay(client,h,o["id"],o["total_amount"]+1,"overpay").status_code==409
    p=pay(client,h,o["id"],100,"same").json["payment"]
    assert pay(client,h,o["id"],101,"same").status_code==409
    other=token(client,"bob@example.test")
    assert client.get(f"/api/payments/{p['id']}",headers=other).status_code==404
    assert client.post(f"/api/payments/{p['id']}/refunds",
        json={"amount":1,"idempotency_key":"cross-user-refund"},headers=other).status_code==404
@pytest.mark.req("PAY-4")
def test_payment_retry_is_idempotent(client,db_path):
    h=token(client); o=owned_order(client,h)
    a=pay(client,h,o["id"],o["total_amount"],"repeat")
    b=pay(client,h,o["id"],o["total_amount"],"repeat")
    assert a.json["payment"]["id"]==b.json["payment"]["id"]
    assert len([x for x in provider_rows(db_path) if x[0]=="payment"])==1
@pytest.mark.req("PAY-5")
def test_timeout_after_commit_is_unknown_then_retry_recovers(client,app,db_path):
    h=token(client); o=owned_order(client,h); provider=app.extensions["provider"]
    provider.set_next_fault("timeout_after")
    a=pay(client,h,o["id"],o["total_amount"],"uncertain")
    assert a.status_code==202 and a.json["payment"]["status"]=="unknown"
    b=pay(client,h,o["id"],o["total_amount"],"uncertain")
    assert b.status_code==200 and b.json["payment"]["status"]=="succeeded"
    assert len(provider_rows(db_path))==1
@pytest.mark.req("PAY-5")
def test_provider_rejection_is_failure(client,app):
    h=token(client); o=owned_order(client,h); app.extensions["provider"].set_next_fault("reject")
    r=pay(client,h,o["id"],100,"declined")
    assert r.status_code==402 and r.json["payment"]["status"]=="failed"
@pytest.mark.req("PAY-6")
def test_local_persistence_failure_recoverable(client,app,db_path,hooks):
    h=token(client); o=owned_order(client,h)
    def fail(**_): raise RuntimeError("simulated process crash after provider response")
    hooks["after_provider_charge"]=fail
    # The crash may surface as an exception or as a 500, depending on Flask's testing mode.
    try:
        crashed=pay(client,h,o["id"],o["total_amount"],"crash-window")
        assert crashed.status_code>=500
    except RuntimeError:
        pass
    hooks.clear()
    r=pay(client,h,o["id"],o["total_amount"],"crash-window")
    assert r.status_code==200 and r.json["payment"]["status"]=="succeeded"
    assert len(provider_rows(db_path))==1
@pytest.mark.req("PAY-7")
def test_reconciliation_resolves_unknown(client,app,db_path):
    h=token(client); o=owned_order(client,h); app.config["ENABLE_INTERNAL_ENDPOINTS"]=True
    app.extensions["provider"].set_next_fault("timeout_after")
    r=pay(client,h,o["id"],o["total_amount"],"reconcile-me")
    assert r.status_code==202
    done=client.post("/api/internal/reconcile",json={},headers={})
    assert done.status_code==200 and done.json["reconciled"]>=1
    check=pay(client,h,o["id"],o["total_amount"],"reconcile-me")
    assert check.json["payment"]["status"]=="succeeded"
@pytest.mark.req("PAY-8")
def test_refund_cap_and_idempotency(client,db_path):
    h=token(client); o=owned_order(client,h); p=pay(client,h,o["id"],o["total_amount"],"cap-pay").json["payment"]
    path=f"/api/payments/{p['id']}/refunds"
    r=client.post(path,json={"amount":p["amount"],"idempotency_key":"full-ref"},headers=h)
    assert r.status_code==200
    assert client.post(path,json={"amount":1,"idempotency_key":"too-much"},headers=h).status_code==409
    assert len([x for x in provider_rows(db_path) if x[0]=="refund"])==1
