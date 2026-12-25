import pytest

from app.labels import sky_phase
from app.templating import templates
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


def test_sky_follows_the_hour():
    assert [sky_phase(h) for h in (4, 5, 8, 9, 15, 16, 17, 18, 23)] == [
        "night", "dawn", "dawn", "day", "day", "dusk", "dusk", "night", "night"]


@pytest.mark.parametrize("used,quota,css,p", [(30, 120, "sky day", "0.25"), (120, 120, "sky day asleep", "1"),
                                              (150, 120, "sky day asleep", "1"), (0, 0, "sky day asleep", "1")])
def test_sky_clock_position(monkeypatch, used, quota, css, p):
    monkeypatch.setattr("app.templating.sky_phase", lambda hour: "day")
    html = templates.env.from_string('{% import "_macros.html" as m %}{% call m.sky_clock(u, q) %}{% endcall %}').render(u=used, q=quota)
    assert f'class="{css}"' in html and f'style="--p:{p}"' in html


@pytest.mark.parametrize("left,mood", [(120, "happy"), (60, "happy"), (59, "calm"), (10, "sleepy"), (1, "sleepy"), (0, "asleep")])
def test_owl_mood(left, mood):
    html = templates.env.from_string('{% import "_macros.html" as m %}{{ m.mood_of(left, 120) }}').render(left=left)
    assert html.strip() == mood


@pytest.mark.parametrize("back,target", [("overview", "/parent?child=1&saved=1"), ("", "/parent/requests?child=1&saved=1"),
                                         ("https://evil.example", "/parent/requests?child=1&saved=1")])
def test_answer_request_returns_to_page(client, csrf, back, target):
    client.post("/child/requests", data={"csrf": csrf, "child_id": 1, "kind": "more_time"})
    assert "Cho thêm 15 phút" in client.get("/parent").text
    r = client.post("/requests/1/decide", data={"csrf": csrf, "decision": "deny", "back": back}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == target


def test_schedule_grid_is_7x48(client, csrf):
    assert client.get("/parent/rules").text.count('name="slot"') == 7 * 48


def test_other_parents_child_is_not_shown(client, csrf):
    # IDOR: ?child=2 thuộc phụ huynh khác -> trang con không lộ, rơi về con của mình
    assert "Khac" not in client.get("/parent?child=2").text
    assert client.get("/child?child=2").status_code == 404
    assert client.get("/reports/2").status_code == 404
    assert client.get("/audit/2").status_code == 404
