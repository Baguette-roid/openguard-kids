"""Kiểm thử tăng cường bảo mật server, schema, CSV, WebSocket và các cơ chế đã hoàn thiện."""
from datetime import timedelta

from app.db import SessionLocal
from app.models import Device, EventRow, Parent, now
from app.security import MAX_PASSWORD_LEN, hash_password, token_hash, verify_password
from tests.conftest import PW, login


def test_security_headers_present(client):
    r = client.get("/login")
    assert r.headers.get("x-frame-options") == "DENY"
    assert r.headers.get("x-content-type-options") == "nosniff"
    assert r.headers.get("referrer-policy") == "same-origin"
    assert "frame-ancestors 'none'" in r.headers.get("content-security-policy", "")
    assert r.headers.get("cache-control") == "no-store"


def test_password_max_length_prevents_argon2_dos():
    too_long = "A" * (MAX_PASSWORD_LEN + 1)
    try:
        hash_password(too_long)
        assert False, "Phải từ chối mật khẩu quá dài"
    except ValueError:
        pass
    h = hash_password("MatKhauHopLe123")
    assert verify_password(too_long, h) is False


def test_csv_formula_injection_sanitized(client, auth, csrf):
    import time
    r = client.post("/events", json={"events": [{
        "idem_key": "csv-inj-0001",
        "ts": int(time.time()),
        "device_id": client.pair.device_id,
        "child_id": "1",
        "type": "app_stop",
        "subject": "=SUM(1+1)",
        "duration_sec": 120,
        "policy_id": 1,
    }]}, headers=auth)
    assert r.status_code == 200
    csv_resp = client.get("/reports/1/week.csv")
    assert csv_resp.status_code == 200
    assert "'=SUM(1+1)" in csv_resp.text


def test_refresh_token_expiry_rejected(client):
    with SessionLocal() as db:
        d = db.get(Device, int(client.pair.device_id))
        d.refresh_expires_at = now() - timedelta(minutes=1)
        db.commit()
    r = client.post("/enroll/refresh", json={"refresh_token": client.pair.refresh_token})
    assert r.status_code == 401


def test_change_password_and_session_invalidation(client):
    csrf_token = login(client)
    new_pw = "MatKhauMoiRatManh123"
    r = client.post("/auth/change-password",
                    data={"csrf": csrf_token, "old_password": PW, "new_password": new_pw},
                    follow_redirects=False)
    assert r.status_code == 303

    # Đăng nhập bằng mật khẩu cũ phải thất bại, mật khẩu mới thành công
    assert client.post("/auth/login", data={"email": "p@x.vn", "password": PW}).status_code == 401
    assert client.post("/auth/login", data={"email": "p@x.vn", "password": new_pw}, follow_redirects=False).status_code == 303


def test_heartbeat_rejects_mismatched_device_and_negative_duration(client, auth):
    r = client.post("/heartbeat", json={
        "device_id": "999",
        "agent_ts": 1700000000,
        "used_sec": 10,
        "policy_version": 0,
    }, headers=auth)
    assert r.status_code == 403

    bad_ev = client.post("/events", json={"events": [{
        "idem_key": "neg-dur-0001",
        "ts": 1700000000,
        "device_id": client.pair.device_id,
        "child_id": "1",
        "type": "app_stop",
        "subject": "notepad.exe",
        "duration_sec": -100,
        "policy_id": 1,
    }]}, headers=auth)
    assert bad_ev.status_code == 422


def test_reports_surface_clock_tamper_and_agent_alerts(client, auth, csrf):
    import time
    now_ts = int(time.time())
    r = client.post("/events", json={"events": [
        {"idem_key": "tamper-0001", "ts": now_ts, "device_id": client.pair.device_id,
         "child_id": "1", "type": "clock_tamper", "subject": "clock", "duration_sec": 0, "policy_id": 1},
        {"idem_key": "tray-miss-01", "ts": now_ts, "device_id": client.pair.device_id,
         "child_id": "1", "type": "agent_status", "subject": "tray_missing", "duration_sec": 0, "policy_id": 1},
    ]}, headers=auth)
    assert r.status_code == 200

    rep = client.get("/reports/1").json()
    assert len(rep["alerts"]) == 2
    page = client.get("/parent?child=1")
    assert "Cảnh báo an toàn thiết bị" in page.text


def test_policy_form_saves_app_mode_grace_and_group_budgets(client, csrf):
    r = client.post("/policy/1/form", data={
        "csrf": csrf,
        "quota_weekday_min": "60",
        "quota_weekend_min": "120",
        "offline_grace_days": "3",
        "app_mode": "block",
        "budget-games": "30",
        "slot": ["0-20"],
        "blocked_domains": "",
        "allowed_domains": "",
    }, follow_redirects=False)
    assert r.status_code == 303
    pol = client.get("/policy", headers={"Authorization": f"Bearer {client.pair.access_token}"}).json()["policy"]
    assert pol["app_mode"] == "block"
    assert pol["offline_grace_days"] == 3
    assert pol["group_budgets_min"]["games"] == 30


def test_ws_rejects_invalid_token_with_4401(client):
    from starlette.websockets import WebSocketDisconnect
    try:
        with client.websocket_connect("/commands/ws", headers={"Authorization": "Bearer invalid"}) as ws:
            ws.receive_text()
            assert False, "Phải đóng WS với mã 4401"
    except WebSocketDisconnect as exc:
        assert exc.code == 4401


def test_body_too_large_rejected(client, auth):
    r = client.post("/events", content=b"x" * (1024 * 1024 + 1),
                    headers={**auth, "content-type": "application/json"})
    assert r.status_code == 413


def test_device_rate_limit(client, auth):
    codes = [client.get("/requests", headers=auth).status_code for _ in range(121)]
    assert codes[:120] == [200] * 120 and codes[120] == 429


def test_change_password_rate_limited(client):
    csrf_token = login(client)
    codes = [client.post("/auth/change-password", data={"old_password": "sai-mat-khau-123",
             "new_password": "MatKhauMoiRatManh123", "csrf": csrf_token}).status_code for _ in range(6)]
    assert codes[:5] == [400] * 5 and codes[5] == 429
