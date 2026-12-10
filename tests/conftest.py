import os
import tempfile

_tmp = tempfile.mkdtemp()
os.environ["PAYFLOW_DATA"] = _tmp
# Run the suite on Postgres with:  PAYFLOW_TEST_DB_URL=postgresql://user@host/db  pytest
os.environ["PAYFLOW_DB_URL"] = os.environ.get("PAYFLOW_TEST_DB_URL") or f"sqlite:///{_tmp}/test.db"

import pytest
from fastapi.testclient import TestClient

from app import clock, security
from app.db import Base, engine
from app.main import app

security.STRICT = False


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    clock.set_today(None)
    security._fails.clear()
    with TestClient(app) as c:
        c.headers["x-requested-with"] = "payflow"
        yield c
    clock.set_today(None)


@pytest.fixture()
def owner(client):
    r = client.post("/api/auth/setup", json={"business": "Test Shop", "owner_name": "Ade", "username": "ade", "password": "pass1234", "opening_cash_kobo": 100_000_00})
    assert r.status_code == 200, r.text
    return client


def N(naira):
    return int(round(naira * 100))
