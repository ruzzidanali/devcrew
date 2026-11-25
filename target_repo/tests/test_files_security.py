import pytest
from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "ok.txt").write_text("fine")
    (tmp_path / "data_private").mkdir()
    (tmp_path / "data_private" / "x.txt").write_text("TOPSECRET")
    (tmp_path / "secret.txt").write_text("TOPSECRET")
    monkeypatch.chdir(tmp_path)


def test_reads_file_inside_data(sandbox):
    r = client.get("/files/ok.txt")
    assert r.status_code == 200 and r.text == "fine"


@pytest.mark.parametrize("p", [
    "..%5Cdata_private%5Cx.txt",   # sibling directory sharing the "data" prefix
    "..%5Csecret.txt",
    "..%2Fsecret.txt",
    "..%5C..%5Csecret.txt",
])
def test_traversal_never_leaks(sandbox, p):
    r = client.get("/files/" + p)
    assert "TOPSECRET" not in r.text
    assert r.status_code in (400, 404)
