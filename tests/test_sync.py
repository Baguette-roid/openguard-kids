"""Đồng bộ agent ↔ server thật (TestClient làm transport httpx), ghim chứng chỉ, kênh tray, vòng lặp agent."""
import datetime as dt
import socket
import ssl
import threading
from datetime import timedelta

import httpx
import pytest

from app.db import SessionLocal
from app.models import PairingCode, now
from app.routers.enroll import enroll_limit
from ogk_agent import localapi
from ogk_agent.cache import Cache
from ogk_agent.events import make_event
from ogk_agent.service import Agent, effective_policy
from ogk_agent.sync_client import SyncClient, pinned_context, spki_pin, verify_policy
from ogk_agent.tray.ui import fmt_remaining, warn_due
from shared.schemas import Action, AppRule, Command, CommandKind, EventType, Policy, SignedPolicy


def pair_code(child_id=1, code="ABCD2345"):
    with SessionLocal() as db:
        db.add(PairingCode(code=code, child_id=child_id, expires_at=now() + timedelta(minutes=10)))
        db.commit()
    return code


@pytest.fixture()
def sync(client, tmp_path):
    enroll_limit.hits.clear()  # bộ giới hạn 10 lần/10 phút dùng chung giữa các test
    s = SyncClient(Cache(tmp_path / "c.db"), http=client, server_url="http://testserver")
    s.enroll(pair_code())
    return s


def ev(s, subject="game.exe"):
    return make_event(EventType.app_start, subject, device_id=s.device_id, child_id=s.child_id, policy_id=0)


def test_enroll_then_policy_verified_and_updated(client, csrf, sync):
    assert sync.enrolled and sync.child_id == "1" and sync.policy.version == 0
    p = sync.policy.model_copy(update={"quota_weekday_min": 30}).model_dump(mode="json")
    assert client.put("/policy/1", json=p, headers={"X-CSRF-Token": csrf}).status_code == 200
    reply, _ = sync.sync(0, False)
    assert reply.policy_version == 1 and sync.policy.quota_weekday_min == 30
    assert sync.cache.load_policy().policy.version == 1  # có trong bộ đệm cho lúc offline


def test_tampered_policy_rejected_keeps_old(sync):
    old = sync.policy
    forged = SignedPolicy(policy=old.model_copy(update={"quota_weekday_min": 1440}),
                          sig=sync.cache.load_policy().sig)
    assert not verify_policy(forged, sync.cache.get("policy_key"))
    sync.cache.set("policy_key", "khoa-sai")  # mọi chữ ký từ server giờ đều "sai"
    assert sync.fetch_policy() is False
    assert sync.policy == old and sync.cache.load_policy().policy == old


def test_expired_access_token_refreshes(sync):
    old_refresh = sync.cache.get("refresh")
    sync.cache.set("token", "het-han")
    reply, _ = sync.sync(10, False)
    assert reply is not None and sync.cache.get("refresh") != old_refresh


def test_offline_then_sync_without_duplicates(client, sync, tmp_path):
    for _ in range(3):
        sync.cache.enqueue(ev(sync))
    batch = [e.model_dump(mode="json") for e in sync.cache.pending()]

    def down(_req):
        raise httpx.ConnectError("mất mạng")
    offline = SyncClient(sync.cache, http=httpx.Client(transport=httpx.MockTransport(down), base_url="http://x"))
    assert offline.sync(0, False) == (None, [])
    assert len(sync.cache.pending()) == 3 and offline.policy == sync.policy  # chạy bằng bộ đệm

    assert sync.sync(0, False)[0] is not None and sync.cache.pending() == []
    r = client.post("/events", json={"events": batch},
                    headers={"Authorization": f"Bearer {sync.cache.get('token')}"})
    assert r.json() == {"accepted": 0, "duplicates": 3}


def test_fail_open_after_grace_days(sync):
    sync.cache.set("last_sync_ts", "1")
    assert sync.offline_expired()
    sync.cache.set("last_sync_ts", str(int(dt.datetime.now().timestamp())))
    assert not sync.offline_expired()


def test_emergency_command_via_heartbeat_once(client, csrf, sync):
    client.post("/commands/1", data={"cmd": "lock", "csrf": csrf})
    _, cmds = sync.sync(0, False)
    assert [c.kind for c in cmds] == [CommandKind.lock]
    assert sync.accept(cmds[0]) is False  # WebSocket mang lại cùng id: bỏ qua
    agent = Agent(sync.cache, sync, appctl=FakeApps(), users=lambda: [1])
    agent.on_command(cmds[0])
    agent.tick(1)
    assert agent.locked and "khóa" in agent.reason


def test_wipe_clears_queue_keeps_policy(client, csrf, sync):
    sync.cache.enqueue(ev(sync))
    sync.cache.set("used_sec", "100")
    client.post("/children/1/wipe", data={"confirm": "true", "csrf": csrf})
    # sync() đẩy hàng đợi trước khi xử lý lệnh; gọi heartbeat trực tiếp để thấy wipe xóa hàng đợi còn lại.
    cmds = [c for c in sync.heartbeat(0, False).commands if sync.accept(c)]
    assert [c.kind for c in cmds] == [CommandKind.wipe]
    assert sync.cache.pending() == [] and sync.cache.get("used_sec") is None
    assert sync.cache.load_policy() is not None and sync.enrolled


def test_ws_message_dedup(sync):
    got = []
    sync.on_ws_message(Command(id=99, kind=CommandKind.add_time, minutes=15).model_dump_json(), got.append)
    sync.on_ws_message(Command(id=99, kind=CommandKind.add_time, minutes=15).model_dump_json(), got.append)
    assert len(got) == 1


def test_parent_login_for_uninstall(client, sync):
    from conftest import PW
    assert sync.parent_login_ok("p@x.vn", PW)
    assert not sync.parent_login_ok("p@x.vn", "sai-mat-khau-123")
    sync.http.cookies.clear()
    assert not sync.parent_login_ok("other@x.vn", PW)  # phụ huynh khác, mật khẩu đúng: không được gỡ


# ---- ghim chứng chỉ ----

def _cert():
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "ogk-test")])
    t = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(1).not_valid_before(t).not_valid_after(t + timedelta(days=1)).sign(key, hashes.SHA256()))
    return (cert.public_bytes(serialization.Encoding.PEM),
            key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                              serialization.NoEncryption()),
            cert.public_bytes(serialization.Encoding.DER))


def test_cert_pinning(tmp_path):
    pem, key, der = _cert()
    (tmp_path / "c.pem").write_bytes(pem)
    (tmp_path / "k.pem").write_bytes(key)
    srv_ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    srv_ctx.load_cert_chain(tmp_path / "c.pem", tmp_path / "k.pem")
    lsock = socket.create_server(("127.0.0.1", 0))
    port = lsock.getsockname()[1]

    def serve():
        for _ in range(2):
            conn, _a = lsock.accept()
            try:
                srv_ctx.wrap_socket(conn, server_side=True).close()
            except (ssl.SSLError, OSError):
                conn.close()
    threading.Thread(target=serve, daemon=True).start()

    good = pinned_context(spki_pin(der)).wrap_socket(socket.create_connection(("127.0.0.1", port)))
    good.close()
    with pytest.raises(ssl.SSLError):
        pinned_context("A" * 43 + "=").wrap_socket(socket.create_connection(("127.0.0.1", port)))
    lsock.close()


# ---- kênh tray ↔ service ----

def test_localapi_token_and_dispatch(tmp_path):
    token = localapi.new_token(tmp_path / "t")
    httpd = localapi.serve(lambda path, body: {"path": path, **body}, token, 0)
    port = httpd.server_address[1]
    try:
        assert localapi.call("/tray", {"idle_sec": 1}, token=token, port=port) == {"path": "/tray", "idle_sec": 1}
        with pytest.raises(RuntimeError):
            localapi.call("/tray", token="sai", port=port)
    finally:
        httpd.shutdown()


def test_agent_handle_tray_and_stop(sync):
    agent = Agent(sync.cache, sync, appctl=FakeApps(), users=lambda: [])
    s = agent.handle("/tray", {"idle_sec": 3, "session_locked": False})
    assert s["enrolled"] and s["lock"] is False and s["author"] == "Mẹ"
    assert agent.handle("/request", {"kind": "more_time", "note": "làm bài"})["status"] == "pending"
    agent.handle("/stop", {})
    assert agent.stop_event.is_set()
    assert any(e.subject == "tray_missing" for e in sync.cache.pending())


def test_foreground_from_tray_pid(sync):
    import os
    import psutil
    agent = Agent(sync.cache, sync, appctl=FakeApps(), users=lambda: [])
    agent.handle("/tray", {"fg_pid": os.getpid()})  # service ở session 0 dùng pid do tray báo
    assert agent._foreground()[1] == psutil.Process().name()


# ---- vòng lặp agent (fake AppControl) ----

class FakeApps:
    def __init__(self):
        self.killed = []

    def foreground_group(self, policy):
        return None

    def scan(self, policy):
        return [(r.name, "bị chặn") for r in policy.app_rules if not r.group and policy.app_mode == Action.allow]

    def track(self):
        pass

    def stop(self):
        pass


def test_fail_open_skips_time_lock(sync):
    sync.policy = sync.policy.model_copy(update={"schedule": [[False] * 48] * 7})  # ngoài khung giờ cả tuần
    agent = Agent(sync.cache, sync, appctl=FakeApps(), users=lambda: [1])
    agent.tick(1)
    assert agent.locked
    sync.cache.set("last_sync_ts", "1")
    agent.tick(1)
    assert not agent.locked and agent.fail_open
    assert any(e.subject == "offline_fail_open" for e in sync.cache.pending())


def test_effective_policy_blocks_exhausted_group():
    p = Policy(version=1, child_id="1", schedule=[[True] * 48] * 7,
               app_rules=[AppRule(name="game.exe", group="games"), AppRule(name="paint.exe", group="art")])
    assert [r.name for r in effective_policy(p, ["games"]).app_rules if not r.group] == ["game.exe"]
    allow = p.model_copy(update={"app_mode": Action.block})
    assert [r.name for r in effective_policy(allow, ["games"]).app_rules] == ["paint.exe"]


def test_tray_helpers():
    assert fmt_remaining(3900) == "Còn 1 giờ 05 phút" and fmt_remaining(299) == "Còn 4 phút"
    assert fmt_remaining(None) == "Chưa kết nối dịch vụ"
    assert warn_due(301, 299) == 5 and warn_due(299, 290) is None and warn_due(None, 10) is None


def test_added_time_reported_right_after_command(client, sync, tmp_path):
    from app.models import Device
    agent = Agent(sync.cache, sync)
    agent.on_command(Command(id=901, kind=CommandKind.add_time, minutes=15))
    assert agent.sync_soon
    agent.do_sync()
    with SessionLocal() as db:
        assert db.get(Device, int(sync.device_id)).bonus_sec == 900


def test_open_time_reported(client, sync):
    from app.models import Device
    agent = Agent(sync.cache, sync)
    agent.limits.add_time(15)
    agent.do_sync()
    with SessionLocal() as db:
        assert db.get(Device, int(sync.device_id)).open_sec == 900
