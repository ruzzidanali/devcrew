import os
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def setup_module(module):
    os.makedirs("data", exist_ok=True)
    with open("data/test.txt", "w", encoding="utf-8") as f:
        f.write("hello world")
    with open("data/test.json", "w", encoding="utf-8") as f:
        f.write('{"key": "value"}')

def teardown_module(module):
    if os.path.exists("data/test.txt"):
        os.remove("data/test.txt")
    if os.path.exists("data/test.json"):
        os.remove("data/test.json")
    if os.path.exists("data"):
        try:
            os.rmdir("data")
        except OSError:
            pass

def test_get_file_success_txt():
    response = client.get("/files/test.txt")
    assert response.status_code == 200
    assert response.text == "hello world"

def test_get_file_success_json():
    response = client.get("/files/test.json")
    assert response.status_code == 200
    assert response.json() == {"key": "value"}

def test_get_file_not_found():
    response = client.get("/files/nonexistent_file_12345.txt")
    assert response.status_code == 404

def test_path_traversal_attempt():
    response = client.get("/files/../../app/main.py")
    assert response.status_code in (400, 404)
    # Ensure it doesn't leak source code
    if response.status_code == 200:
        assert "FastAPI" not in response.text
