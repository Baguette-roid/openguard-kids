import pytest

PAGES = ["/login", "/parent", "/parent/rules", "/parent/requests", "/parent/audit", "/parent/devices",
         "/child", "/child/privacy", "/child/log", "/blocked"]


@pytest.mark.parametrize("path", PAGES)
def test_page_renders(client, path):
    r = client.get(path, params={"child": 2})
    assert r.status_code == 200 and "</html>" in r.text
    assert "http://" not in r.text and "https://" not in r.text  # không tải gì từ bên thứ ba


def test_schedule_grid_is_7x48(client):
    assert client.get("/parent/rules").text.count('name="slot"') == 7 * 48


def test_child_sees_audit_without_ip(client):
    assert "192.168." in client.get("/parent/audit").text
    assert "192.168." not in client.get("/child/log").text


def test_preview_save_rejects_open_redirect(client):
    r = client.post("/preview-save", params={"next": "//evil.example"}, follow_redirects=False)
    assert r.headers["location"].startswith("/parent?")
