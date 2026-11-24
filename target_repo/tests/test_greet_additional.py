from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_greet_edge_cases():
    # Exactly 20 chars
    name_20 = "12345678901234567890"
    resp = client.get(f"/greet/{name_20}")
    assert resp.status_code == 200
    assert resp.json() == {"greeting": f"Hello, {name_20}!"}

    # 21 chars
    name_21 = "123456789012345678901"
    resp2 = client.get(f"/greet/{name_21}")
    assert resp2.status_code == 400
    assert resp2.json() == {"error": "name too long"}
