def login(client,email="alice@example.test"):
    return client.post("/api/login",json={"email":email,"password":"password123"})
def test_health_and_login(client):
    assert login(client).status_code==200
def test_orders_requires_auth(client):
    assert client.get("/api/orders").status_code==401
