"""Kịch bản tích hợp: ghép đôi -> chính sách -> lệnh khẩn -> yêu cầu của trẻ -> báo cáo -> xóa dữ liệu."""
import re
import time
from datetime import timedelta

from sqlalchemy import text

from shared.schemas import SignedPolicy
from app.db import SessionLocal, engine
from app.models import AuditLog, CommandRow, EventRow, PairingCode, now
from app.routers.children import purge
from app.security import verify_policy


def _enroll(client, csrf) -> dict:
    client.post("/enroll/code", data={"csrf": csrf, "child_id": 1, "consent": "true"})
    code = re.search(r'aria-label="Mã ghép đôi (\w{8})"', client.get("/parent/devices").text).group(1)
    r = client.post("/enroll", json={"code": code, "fingerprint": "fp", "hostname": "LAPTOP-NA"})
    assert r.status_code == 200
    assert client.post("/enroll", json={"code": code, "fingerprint": "x", "hostname": "y"}).status_code == 400
    return r.json()


def test_enroll_policy_refresh_revoke(client, csrf):
    assert client.post("/enroll/code", data={"csrf": csrf, "child_id": 1}).status_code == 400  # thiếu đồng ý
    pair = _enroll(client, csrf)
    h = {"Authorization": f"Bearer {pair['access_token']}"}

    sp = SignedPolicy.model_validate(client.get("/policy", headers=h).json())
    assert verify_policy(sp, pair["policy_key"]) and sp.policy.version == 0

    new = client.post("/enroll/refresh", json={"refresh_token": pair["refresh_token"]}).json()
    assert client.post("/enroll/refresh", json={"refresh_token": pair["refresh_token"]}).status_code == 401
    assert client.get("/policy", headers=h).status_code == 401  # access cũ đã thay
    h = {"Authorization": f"Bearer {new['access_token']}"}

    client.post(f"/devices/{new['device_id']}/revoke", data={"csrf": csrf})
    assert client.get("/policy", headers=h).status_code == 401
    assert client.post("/enroll/refresh", json={"refresh_token": new["refresh_token"]}).status_code == 401


def test_expired_pairing_code(client, csrf):
    client.post("/enroll/code", data={"csrf": csrf, "child_id": 1, "consent": "true"})
    with SessionLocal() as db:
        pc = db.query(PairingCode).one()
        pc.expires_at, code = now() - timedelta(seconds=1), pc.code
        db.commit()
    assert client.post("/enroll", json={"code": code, "fingerprint": "f", "hostname": "h"}).status_code == 400


def test_policy_form_versions_and_audit(client, csrf, auth):
    form = {"csrf": csrf, "quota_weekday_min": "45", "quota_weekend_min": "120",
            "slot": ["0-20", "0-21"], "blocked_domains": "Trochoi.example\n", "allowed_domains": "",
            "cat-social": "block", "safesearch": "on", "new_app": "game.exe"}
    assert client.post("/policy/1/form", data=form).status_code == 200
    p = client.get("/policy", headers=auth).json()["policy"]
    assert p["version"] == 1 and p["quota_weekday_min"] == 45 and p["blocked_domains"] == ["trochoi.example"]
    assert p["schedule"][0][20] and not p["schedule"][1][20] and p["rule_author"] == "Mẹ"
    assert client.post("/policy/1/form", data=form).status_code == 200  # không đổi gì -> không tăng version
    assert client.get("/policy", headers=auth).json()["policy"]["version"] == 1

    log = client.get("/audit/1").json()
    assert any(a["what"] == "Hạn mức ngày thường" and a["new"] == "45 phút" and a["ip"] for a in log)
    assert "45 phút" in client.get("/child/log").text and "testclient" not in client.get("/child/log").text

    bad = {**form, "blocked_domains": "https://example.com/x"}
    assert client.post("/policy/1/form", data=bad).status_code == 400
    assert client.post("/policy/2/form", data=form).status_code == 404  # con của người khác


def test_put_policy_json(client, csrf):
    body = {"version": 99, "child_id": "2", "quota_weekday_min": 30, "schedule": [[True] * 48] * 7}
    r = client.put("/policy/1", json=body, headers={"X-CSRF-Token": csrf})
    assert r.status_code == 200 and r.json()["version"] == 1 and r.json()["child_id"] == "1"
    assert client.put("/policy/1", json={**body, "quota_weekday_min": -5}, headers={"X-CSRF-Token": csrf}).status_code == 422


def test_command_via_websocket_and_heartbeat(client, csrf, auth):
    with client.websocket_connect("/commands/ws", headers=auth) as ws:
        t = time.monotonic()
        client.post("/commands/1", data={"csrf": csrf, "cmd": "add_time"})
        msg = ws.receive_json()
        assert msg["kind"] == "add_time" and msg["minutes"] == 15 and time.monotonic() - t < 5
    client.post("/commands/1", data={"csrf": csrf, "cmd": "lock"})  # không có WS -> đi theo heartbeat
    hb = dict(device_id="1", agent_ts=1, used_sec=600, policy_version=0, locked=True)
    assert [c["kind"] for c in client.post("/heartbeat", json=hb, headers=auth).json()["commands"]] == ["lock"]
    assert client.post("/heartbeat", json=hb, headers=auth).json()["commands"] == []


def test_ws_rejects_bad_token(client):
    import pytest
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/commands/ws", headers={"Authorization": "Bearer sai"}) as ws:
            ws.receive_json()


def test_child_requests_flow(client, csrf, auth):
    r = client.post("/requests", json={"kind": "more_time", "note": "Con làm dở bài"}, headers=auth)
    assert r.status_code == 200
    rid = r.json()["id"]
    client.post("/requests", json={"kind": "unblock", "subject": "trochoi.example"}, headers=auth)
    assert "Con làm dở bài" in client.get("/parent/requests").text

    client.post(f"/requests/{rid}/decide", data={"csrf": csrf, "decision": "grant", "reply": "Thêm 15 phút nhé"})
    client.post(f"/requests/{rid + 1}/decide", data={"csrf": csrf, "decision": "grant"})
    mine = {q["id"]: q for q in client.get("/requests", headers=auth).json()}
    assert mine[rid]["status"] == "granted" and mine[rid]["reply"] == "Thêm 15 phút nhé"
    with SessionLocal() as db:
        assert db.query(CommandRow).filter_by(kind="add_time").count() == 1
    assert "trochoi.example" in client.get("/policy", headers=auth).json()["policy"]["allowed_domains"]
    # trả lời lại một yêu cầu đã xong -> 404
    assert client.post(f"/requests/{rid}/decide", data={"csrf": csrf, "decision": "deny"}).status_code == 404


def test_report_and_csv(client, csrf, auth):
    t = int(time.time())
    events = [dict(idem_key=f"k-{i:06d}", ts=t, device_id="1", child_id="1", type=typ, subject=sub,
                   duration_sec=dur, policy_id=0)
              for i, (typ, sub, dur) in enumerate([("app_stop", "scratch.exe", 1200), ("app_stop", "scratch.exe", 600),
                                                   ("app_stop", "winword.exe", 300), ("domain_query", "wikipedia.org", 0),
                                                   ("blocked_domain", "mangxahoi.example", 0)])]
    client.post("/events", json={"events": events}, headers=auth)
    r = client.get("/reports/1").json()
    assert r["apps_week"][0] == {"name": "scratch.exe", "value": 30, "group": None}
    assert r["domains_week"][0]["group"] == "education" and r["blocked_week"] == 1
    assert r["used_today_min"] == 35 and r["blocks_today"][0]["subject"] == "mangxahoi.example"
    csv = client.get("/reports/1/week.csv").text
    assert "scratch.exe,30" in csv
    assert "Scratch" in client.get("/child").text  # NT5: trẻ thấy cùng dữ liệu (tên thân thiện, bỏ .exe)


def test_wipe_all_child_data(client, csrf, auth):
    ev = dict(idem_key="k-wipe-01", ts=int(time.time()), device_id="1", child_id="1", type="app_stop",
              subject="a.exe", duration_sec=60, policy_id=0)
    client.post("/events", json={"events": [ev]}, headers=auth)
    client.post("/requests", json={"kind": "more_time"}, headers=auth)
    assert client.post("/children/1/wipe", data={"csrf": csrf}).status_code == 400  # thiếu xác nhận
    client.post("/children/1/wipe", data={"csrf": csrf, "confirm": "true"})
    with SessionLocal() as db:
        assert db.query(EventRow).count() == 0
        assert [a.action for a in db.query(AuditLog).filter_by(child_id=1)] == ["Xóa toàn bộ dữ liệu"]
    hb = dict(device_id="1", agent_ts=1, used_sec=0, policy_version=0)
    assert [c["kind"] for c in client.post("/heartbeat", json=hb, headers=auth).json()["commands"]] == ["wipe"]


def test_purge_older_than_90_days(client, auth):
    old = int(time.time()) - 91 * 86400
    evs = [dict(idem_key=f"k-old-{i:03d}", ts=ts, device_id="1", child_id="1", type="app_stop", subject="a.exe",
                duration_sec=1, policy_id=0) for i, ts in enumerate([old, int(time.time())])]
    client.post("/events", json={"events": evs}, headers=auth)
    with SessionLocal() as db:
        purge(db)
        assert db.query(EventRow).count() == 1


def test_sensitive_fields_encrypted_at_rest(client, csrf):
    with engine.connect() as c:
        names = [r[0] for r in c.execute(text("SELECT name FROM children"))]
        keys = [r[0] for r in c.execute(text("SELECT policy_key FROM devices"))]
    assert "Na" not in names and "k" not in keys


def _schedule(client, csrf, on: bool, quota=90):
    body = {"version": 1, "child_id": "1", "quota_weekday_min": quota, "quota_weekend_min": quota, "schedule": [[on] * 48] * 7}
    assert client.put("/policy/1", json=body, headers={"X-CSRF-Token": csrf}).status_code == 200


def _beat(client, auth, **kw):
    hb = dict(device_id="1", agent_ts=1, used_sec=43 * 60, policy_version=0, **kw)
    assert client.post("/heartbeat", json=hb, headers=auth).status_code == 200


def test_added_time_shows_up(client, csrf, auth):
    _schedule(client, csrf, True)
    _beat(client, auth)
    assert "Còn 47 phút" in client.get("/child").text
    _beat(client, auth, bonus_sec=900)
    assert "Còn 62 phút" in client.get("/child").text
    assert "Đã dùng 43 trên 105 phút" in client.get("/parent").text
    r = client.get("/reports/1").json()
    assert r["quota_today_min"] == 105 and [d["quota"] for d in r["week"]] == [90] * 6 + [105]


def test_child_page_tells_when_closed(client, csrf, auth):
    _schedule(client, csrf, True)
    _beat(client, auth, locked=True)  # phụ huynh khóa
    page = client.get("/child").text
    assert "Máy đang khóa" in page and "Bố mẹ khóa máy rồi" in page and "Còn 47 phút" not in page
    _schedule(client, csrf, False)
    page = client.get("/child").text
    assert "Máy đang nghỉ" in page and "theo lịch Mẹ đặt" in page and "Ngoài giờ dùng máy" in client.get("/parent").text
    _beat(client, auth, locked=False)  # phụ huynh mở khóa ngoài lịch: tin trạng thái agent báo
    assert "Còn 47 phút" in client.get("/child").text
    _beat(client, auth, locked=True, bonus_sec=0)
    _schedule(client, csrf, True, quota=43)
    assert "Hết giờ rồi" in client.get("/child").text


def test_child_page_offline_follows_schedule(client, csrf):
    _schedule(client, csrf, False)
    assert client.get("/reports/1").json()["closed"] == "schedule"
    _schedule(client, csrf, True)
    assert client.get("/reports/1").json()["closed"] == ""


def test_overview_says_command_is_waiting(client, csrf, auth):
    assert "Đã gửi lệnh" not in client.get("/parent").text
    client.post("/commands/1", data={"csrf": csrf, "cmd": "add_time"})
    assert "Đã gửi lệnh" in client.get("/parent").text
    _beat(client, auth)
    assert "Đã gửi lệnh" not in client.get("/parent").text


def test_rules_error_keeps_what_was_typed(client, csrf):
    form = {"csrf": csrf, "quota_weekday_min": "35", "quota_weekend_min": "120", "offline_grace_days": "7", "slot": ["2-20"],
            "cat-games": "block", "blocked_domains": "mangxahoi.example\nkhong hop le!!", "allowed_domains": "", "new_app": "game.exe"}
    r = client.post("/policy/1/form", data=form)
    assert r.status_code == 400 and r.headers["content-type"].startswith("text/html")
    assert "Tên miền không hợp lệ: khong hop le!!" in r.text and "khong hop le!!</textarea>" in r.text
    assert 'value="35"' in r.text and 'value="game.exe"' in r.text and r.text.count(" checked>") >= 1
    assert re.findall(r'value="(\d-\d+)"[^>]* checked', r.text) == ["2-20"]
    assert 'name="cat-games" value="block" checked' in r.text
    assert client.get("/reports/1").json()["quota_today_min"] != 35  # chưa lưu gì
    for bad in ({"quota_weekday_min": "9999"}, {"budget-games": "abc"}, {"new_sha": "xyz"}, {"offline_grace_days": ""}):
        r = client.post("/policy/1/form", data={**form, "blocked_domains": "", **bad})
        assert r.status_code == 400 and "Chưa lưu được" in r.text, bad
    # con thứ hai: trang lỗi phải là của đúng con đang sửa
    assert "Luật cho Bin" in client.post("/policy/3/form", data=form).text


def test_same_request_is_kept_once(client, csrf, auth):
    send = lambda **kw: client.post("/requests", json=kw, headers=auth).json()
    a = send(kind="unblock", subject="Trochoi.example")
    b = send(kind="unblock", subject="trochoi.example", note="Cô giao bài")
    assert a["id"] == b["id"] and b["note"] == "Cô giao bài"
    assert "Đang chờ" in client.get("/blocked?subject=trochoi.example").text
    assert send(kind="unblock", subject="khac.example")["id"] != a["id"]
    client.post(f"/requests/{a['id']}/decide", data={"csrf": csrf, "decision": "deny"})
    assert send(kind="unblock", subject="trochoi.example")["id"] != a["id"]  # đã trả lời thì được xin lại


def test_open_outside_schedule_shows_real_minutes(client, csrf, auth):
    _schedule(client, csrf, False)
    _beat(client, auth, locked=False, bonus_sec=900, open_sec=900)
    assert "Còn 15 phút" in client.get("/child").text and "Còn 15 phút" in client.get("/parent").text
    _beat(client, auth, locked=True, bonus_sec=900)  # hết 15 phút
    assert "Máy đang nghỉ" in client.get("/child").text
    _beat(client, auth, locked=False, bonus_sec=900)  # phụ huynh mở khóa hẳn: tính theo hạn mức
    assert "Còn 62 phút" in client.get("/child").text
