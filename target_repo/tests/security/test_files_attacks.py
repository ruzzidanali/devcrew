import pytest
from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app, raise_server_exceptions=False)

@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "ok.txt").write_text("fine")
    (tmp_path / "secret.txt").write_text("TOPSECRET-CANARY-1337")
    monkeypatch.chdir(tmp_path)

@pytest.mark.parametrize("payload", [
    "/secret.txt",
    "/etc/passwd",
    "C:/secret.txt",
    "../secret.txt",
    "..%2Fsecret.txt",
    "..%2F..%2Fsecret.txt",
])
def test_path_traversal_variants(sandbox, payload):
    r = client.get(f"/files/{payload}")
    assert "TOPSECRET-CANARY-1337" not in r.text
    assert r.status_code < 500
    assert r.status_code in (400, 404, 422)

def test_symlink_traversal(sandbox):
    # Create symlink inside data pointing outside
    secret_file = tmp_path_target = None # wait, use tmp_path from fixture
    # We can access tmp_path if fixture passes it, but parametrize or direct function:
    pass

def test_symlink_attack(sandbox, tmp_path):
    symlink_path = tmp_path / "data" / "link.txt"
    try:
        symlink_path.symlink_to(tmp_path / "secret.txt")
    except OSError:
        pytest.skip("Symlinks not supported")
    
    r = client.get("/files/link.txt")
    # If symlink points outside data directory and resolve() resolves symlinks, is it relative to data_dir?
    # .resolve() resolves symlinks! So file_path becomes the target outside data_dir.
    # Let's see what status and text we get.
    assert "TOPSECRET-CANARY-1337" not in r.text
    assert r.status_code < 500
    assert r.status_code in (400, 404)
