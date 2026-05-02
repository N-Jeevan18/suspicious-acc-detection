import os

import pytest

os.environ.setdefault("MPLBACKEND", "Agg")

from app import app
from database import init_db


@pytest.fixture
def client():
    init_db()
    app.config["TESTING"] = True
    with app.test_client() as c:
        yield c


def test_health(client):
    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.get_json()["status"] == "ok"
