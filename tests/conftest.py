import base64
import os
import re

os.environ["OGK_DB_URL"] = "sqlite:///./test_ogk.db"
os.environ["OGK_DATA_KEY"] = base64.b64encode(b"k" * 32).decode()  # khóa chỉ dùng cho test
os.environ["OGK_COOKIE_SECURE"] = "0"  # TestClient chạy http://testserver

import pytest
from fastapi.testclient import TestClient

from app.db import Base, SessionLocal, engine
from app.main import app
from app.models import Child, Device, Parent
from app.routers.enroll import issue_tokens
from app.security import hash_password
from app.routers import auth as auth_router
from app.deps import device_limit

PW = "MatKhauDai123"


@pytest.fixture()
def client():
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    auth_router.login_limit.hits.clear()
    auth_router.pw_change_limit.hits.clear()
    device_limit.hits.clear()
    with SessionLocal() as db:
        p = Parent(email="p@x.vn", pw_hash=hash_password(PW), display_name="Mẹ")
        p.children = [Child(name="Na", birth_year=2016)]
        other = Parent(email="other@x.vn", pw_hash=hash_password(PW))
        other.children = [Child(name="Khac", birth_year=2015)]
        db.add_all([p, other])
        db.flush()
        db.add(Child(parent_id=p.id, name="Bin", birth_year=2018))  # id 3: phụ huynh có 2 con
        d = Device(child_id=p.children[0].id, fingerprint="f", hostname="NA-PC", secret_hash="", policy_key="k")
        db.add(d)
        db.flush()
        pair = issue_tokens(d)
        db.commit()
    c = TestClient(app)
    c.pair = pair  # token của thiết bị 1 (con Na, phụ huynh p@x.vn)
    return c


@pytest.fixture()
def auth(client):
    return {"Authorization": f"Bearer {client.pair.access_token}"}


def login(client, email="p@x.vn", pw=PW) -> str:
    """Đăng nhập, trả về mã CSRF lấy từ trang."""
    r = client.post("/auth/login", data={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return re.search(r'name="csrf" value="([^"]+)"', r.text).group(1)


@pytest.fixture()
def csrf(client):
    return login(client)
