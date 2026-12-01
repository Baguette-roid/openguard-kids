import pytest

from conftest import login

PARENT_PAGES = ["/parent", "/parent/rules", "/parent/requests", "/parent/audit", "/parent/devices"]
CHILD_PAGES = ["/child", "/child/privacy", "/child/log", "/blocked?subject=example.org"]


def test_login_page_renders(client):
    r = client.get("/login")
    assert r.status_code == 200 and 'action="/auth/login"' in r.text


@pytest.mark.parametrize("path", PARENT_PAGES + CHILD_PAGES)
def test_pages_need_login(client, path):
    r = client.get(path, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/login"


@pytest.mark.parametrize("path", PARENT_PAGES + CHILD_PAGES)
def test_page_renders(client, csrf, path):
    r = client.get(path)
    assert r.status_code == 200 and "</html>" in r.text
    assert "http://" not in r.text and "https://" not in r.text  # không tải gì từ bên thứ ba


def test_schedule_grid_is_7x48(client, csrf):
    assert client.get("/parent/rules").text.count('name="slot"') == 7 * 48


def test_other_parents_child_is_not_shown(client, csrf):
    # IDOR: ?child=2 thuộc phụ huynh khác -> trang con không lộ, rơi về con của mình
    assert "Khac" not in client.get("/parent?child=2").text
    assert client.get("/child?child=2").status_code == 404
    assert client.get("/reports/2").status_code == 404
    assert client.get("/audit/2").status_code == 404
