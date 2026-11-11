import os

os.environ["OGK_DB_URL"] = "sqlite:///./test_ogk.db"

import pytest
from fastapi.testclient import TestClient

from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import Child, Device, Parent


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        p = Parent(email="p@x.vn", pw_hash="x")
        p.children = [Child(name="Na", birth_year=2016)]
        db.add(p)
        db.flush()
        db.add(Device(child_id=p.children[0].id, fingerprint="f", hostname="h",
                      secret_hash="s", policy_key="k"))
        db.commit()
    return TestClient(app)


@pytest.fixture()
def auth():
    return {"Authorization": "Bearer dev-1"}
