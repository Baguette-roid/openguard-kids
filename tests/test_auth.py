from conftest import PW, login

from app.db import SessionLocal
from app.models import Parent


def test_login_sets_secure_session_cookie(client):
    r = client.post("/auth/login", data={"email": "p@x.vn", "password": PW}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/parent"
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie and "max-age=43200" in cookie


def test_wrong_password(client):
    r = client.post("/auth/login", data={"email": "p@x.vn", "password": "SaiMatKhau99"})
    assert r.status_code == 401 and "không đúng" in r.text


def test_lockout_after_5_failures(client):
    for _ in range(5):
        client.post("/auth/login", data={"email": "p@x.vn", "password": "SaiMatKhau99"})
    r = client.post("/auth/login", data={"email": "p@x.vn", "password": PW})
    assert r.status_code == 423  # đúng mật khẩu vẫn bị khóa 15 phút
    with SessionLocal() as db:
        assert db.query(Parent).filter_by(email="p@x.vn").one().locked_until is not None


def test_ip_rate_limit(client):
    for _ in range(20):
        client.post("/auth/login", data={"email": "nobody@x.vn", "password": "SaiMatKhau99"})
    assert client.post("/auth/login", data={"email": "p@x.vn", "password": PW}).status_code == 429


def test_write_without_csrf_is_rejected(client, csrf):
    r = client.post("/commands/1", data={"cmd": "lock"})
    assert r.status_code == 403
    r = client.post("/commands/1", data={"cmd": "lock", "csrf": "sai"})
    assert r.status_code == 403
    assert client.post("/commands/1", data={"cmd": "lock", "csrf": csrf}, follow_redirects=False).status_code == 303


def test_logout_destroys_server_session(client, csrf):
    token = client.cookies.get("ogk_session")
    client.post("/auth/logout", data={"csrf": csrf})
    client.cookies.set("ogk_session", token)  # dùng lại cookie cũ
    assert client.get("/parent", follow_redirects=False).status_code == 303


def test_admin_cannot_see_children(client):
    from app.security import hash_password
    with SessionLocal() as db:
        db.add(Parent(email="admin@x.vn", pw_hash=hash_password(PW), role="admin"))
        db.commit()
    csrf = login(client, "admin@x.vn")
    assert client.get("/reports/1").status_code == 404
    assert client.get("/parent", follow_redirects=False).status_code == 303
    r = client.post("/auth/parents", data={"email": "new@x.vn", "password": PW, "csrf": csrf})
    assert r.status_code == 200 and "new@x.vn" in r.text


def test_child_link_opens_child_view_once(client, auth):
    url = client.post("/auth/child-link", headers=auth).json()["url"]
    assert client.get(url).url.path == "/child"
    assert "Chào Na" in client.get("/child").text
    assert client.get("/parent", follow_redirects=False).status_code == 303  # child-view không vào trang phụ huynh
    client.cookies.clear()
    assert client.get(url).status_code == 400  # vé chỉ dùng một lần
