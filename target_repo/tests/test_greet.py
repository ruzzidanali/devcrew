from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_greet_alice():
    response = client.get("/greet/Alice")
    assert response.status_code == 200
    assert response.json() == {"greeting": "Hello, Alice!"}

def test_greet_max_length_20():
    name = "a" * 20
    response = client.get(f"/greet/{name}")
    assert response.status_code == 200
    assert response.json() == {"greeting": f"Hello, {name}!"}

def test_greet_too_long():
    name = "a" * 21
    response = client.get(f"/greet/{name}")
    assert response.status_code == 400
    assert response.json() == {"error": "name too long"}

def test_greet_wrong_method():
    response = client.post("/greet/Alice")
    assert response.status_code == 405
