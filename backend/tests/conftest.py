import os, tempfile
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = f"sqlite:///{_tmp}/test.db"
os.environ["SB_COOKIE_SECURE"] = "false"
os.environ["SB_MASTER_KEY"] = "test-master-key-not-for-production"
os.environ["SB_RATE_LIMIT"] = "false"

import pytest
from fastapi.testclient import TestClient
from app.main import app

@pytest.fixture()
def client():
    with TestClient(app, base_url="http://testserver") as c:
        yield c

@pytest.fixture()
def user(client):
    import uuid
    email = f"u{uuid.uuid4().hex[:8]}@example.com"
    r = client.post("/api/auth/signup", json={"email": email, "password": "Sturdy-pass-2026", "accept_terms": True})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    return email
