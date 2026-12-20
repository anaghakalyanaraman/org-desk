import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def client(loaded_db, monkeypatch, tmp_path):
    monkeypatch.setenv("DATABASE_URL", loaded_db)
    monkeypatch.setenv("LLM_PROVIDER", "fake")
    monkeypatch.setenv("EMBEDDINGS_PROVIDER", "hash")
    monkeypatch.setenv("MIN_SCORE", "0.1")
    monkeypatch.setenv("API_KEY", "secret")
    monkeypatch.setenv("CUSTOMER_CONFIG", "tests/fixtures/customer.yaml")
    from orgdesk import api
    from orgdesk.config import Settings
    from orgdesk.service import OrgDesk

    monkeypatch.setattr(api, "desk", OrgDesk(Settings(_env_file=None)))
    return TestClient(api.app)


def test_health(client):
    body = client.get("/health").json()
    assert body["status"] == "ok" and body["documents"] == 3


def test_ask_requires_key(client):
    assert client.post("/ask", json={"user_id": "U_EMP", "question": "time off"}).status_code == 401


def test_ask(client):
    r = client.post("/ask", json={"user_id": "U_EMP", "question": "paid time off notice"},
                    headers={"X-API-Key": "secret"})
    assert r.status_code == 200 and r.json()["answered"]
