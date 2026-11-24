from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_echo_valid():
    response = client.post("/echo", json={"text": "hello"})
    assert response.status_code == 200
    assert response.json() == {"text": "HELLO"}

def test_echo_non_string_int():
    response = client.post("/echo", json={"text": 123})
    assert response.status_code == 422

def test_echo_non_string_null():
    response = client.post("/echo", json={"text": None})
    assert response.status_code == 422

def test_echo_missing_field():
    response = client.post("/echo", json={})
    assert response.status_code == 422

def test_echo_extra_fields():
    response = client.post("/echo", json={"text": "hello", "extra": "field"})
    assert response.status_code == 200
    assert response.json() == {"text": "HELLO"}

def test_echo_invalid_json():
    response = client.post("/echo", data="not json")
    assert response.status_code == 422
