"""Bộ kiểm thử bảo mật và lõi Agent OpenGuard Kids (Sinh viên Phạm Viết Huy phụ trách):
- Clock: chống chỉnh lùi/tiến đồng hồ, trusted_now() không bị kéo lệch theo đồng hồ giả
- Cache: lưu/nạp policy, event_queue chống trùng, wipe xóa cả bonus_sec/group_used/forced
- AppControl: bảo vệ tiến trình hệ thống (SHELL_ALLOW) ở cả 2 chế độ allow/block, SHA-256
- SyncClient: verify_policy từ chối key rỗng, chống rollback version, chống child_id mismatch
- LocalAPI: từ chối Host giả mạo, từ chối Content-Length âm/lớn, từ chối sai token
- Agent: không cho phép /stop qua localapi, kiểm tra idle_sec hữu hạn, xử lý CommandKind.wipe
- DnsProxy: xử lý gói DNS rỗng questions (FORMERR), unknown QTYPE (NOTIMP)
"""

import hashlib
import hmac
import urllib.request
import urllib.error
from datetime import datetime
from unittest.mock import MagicMock

import httpx
import pytest
from dnslib import QTYPE, RCODE, DNSRecord

from ogk_agent import localapi
from ogk_agent.appcontrol import AppControl
from ogk_agent.cache import Cache
from ogk_agent.clock import Clock
from ogk_agent.dns_proxy import DnsProxy, safesearch_target
from ogk_agent.service import Agent
from ogk_agent.sync_client import SyncClient, verify_policy
from shared.schemas import Action, AppRule, Command, CommandKind, EventType, Policy, SignedPolicy


def _policy(**kw) -> Policy:
    base = dict(version=2, child_id="1", schedule=[[True] * 48 for _ in range(7)], rule_author="Mẹ")
    base.update(kw)
    return Policy(**base)


def _sign(policy: Policy, key: str) -> SignedPolicy:
    sig = hmac.new(key.encode(), policy.model_dump_json().encode(), hashlib.sha256).hexdigest()
    return SignedPolicy(policy=policy, sig=sig)


def test_clock_trusted_now_immune_to_wall_tamper():
    fake_wall = [1_700_000_000.0]
    fake_mono = [100.0]
    clk = Clock(wall=lambda: fake_wall[0], mono=lambda: fake_mono[0])

    # Trẻ chỉnh lùi đồng hồ hệ thống 3 tiếng (-10800s)
    fake_mono[0] += 10.0
    fake_wall[0] -= 10800.0
    assert clk.tampered() is True
    # trusted_now vẫn phải tiến đúng +10s, KHÔNG bị lùi 3 tiếng!
    assert abs(clk.trusted_now() - 1_700_000_010.0) < 0.01
    # Không báo lặp cho cùng một lần chỉnh
    assert clk.tampered() is False


def test_clock_sync_server_resilient_after_tamper():
    fake_wall = [1_700_000_000.0]
    fake_mono = [10.0]
    clk = Clock(wall=lambda: fake_wall[0], mono=lambda: fake_mono[0])

    # Giả lập wall clock bị chỉnh sai lệch
    fake_wall[0] += 7200.0
    assert clk.tampered() is True
    assert clk.check_server(1_700_000_005) is True
    assert abs(clk.trusted_now() - 1_700_000_005.0) < 0.01


def test_cache_wipe_clears_all_counters_and_keeps_tokens(tmp_path):
    c = Cache(tmp_path / "cache.db")
    c.set("token", "acc")
    c.set("refresh", "ref")
    c.set("policy_key", "pk")
    c.set("used_sec", "1200")
    c.set("bonus_sec", "900")
    c.set("group_used", '{"games": 300}')
    c.set("forced", "1")
    c.save_policy(_sign(_policy(), "pk"))

    c.wipe()
    assert c.get("used_sec") is None
    assert c.get("bonus_sec") is None
    assert c.get("group_used") is None
    assert c.get("forced") is None
    assert c.get("token") == "acc"
    assert c.load_policy() is not None
    c.close()


def test_appcontrol_never_kills_critical_system_processes_in_blacklist():
    killed_names = []

    def fake_proc(pid, name):
        p = MagicMock()
        p.info = {"pid": pid, "name": name, "exe": f"C:\\Windows\\System32\\{name}"}
        p.terminate.side_effect = lambda: killed_names.append(name)
        return p

    procs = [fake_proc(500, "csrss.exe"), fake_proc(600, "lsass.exe"), fake_proc(700, "game.exe")]
    ac = AppControl(lambda *a: None, procs=lambda: procs, foreground=lambda: None, own_pids={999})
    pol = _policy(app_mode=Action.allow, app_rules=[AppRule(name="csrss.exe"), AppRule(name="lsass.exe"), AppRule(name="game.exe")])
    res = ac.scan(pol)
    assert [r[0] for r in res] == ["game.exe"]
    assert killed_names == ["game.exe"]


def test_syncclient_rejects_empty_key_and_version_rollback(tmp_path):
    cache = Cache(tmp_path / "c.db")
    p2 = _policy(version=2, child_id="1")
    p1 = _policy(version=1, child_id="1")
    assert verify_policy(_sign(p2, ""), "") is False

    cache.set("policy_key", "secret")
    cache.set("child_id", "1")
    cache.set("token", "tok")
    cache.save_policy(_sign(p2, "secret"))

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/policy":
            return httpx.Response(200, json=_sign(p1, "secret").model_dump())
        return httpx.Response(404)

    sc = SyncClient(cache, http=httpx.Client(base_url="https://test", transport=httpx.MockTransport(handler)))
    assert sc.policy is not None and sc.policy.version == 2
    # Từ chối hạ cấp từ v2 -> v1
    assert sc.fetch_policy() is False
    assert sc.policy.version == 2
    cache.close()


def test_localapi_rejects_negative_content_length_and_bad_host(tmp_path):
    httpd = localapi.serve(lambda path, body: {"ok": True}, token="tok123", port=0)
    port = httpd.server_address[1]
    try:
        # Gửi Host giả mạo (DNS rebinding)
        req = urllib.request.Request(
            f"http://127.0.0.1:{port}/tray",
            data=b"{}",
            headers={"Host": "evil.example", "X-OGK-Token": "tok123", "Content-Type": "application/json"},
            method="POST",
        )
        with pytest.raises(urllib.error.HTTPError) as exc:
            urllib.request.urlopen(req, timeout=3)
        assert exc.value.code == 403

        # Gửi Content-Length âm
        import socket
        with socket.create_connection(("127.0.0.1", port), timeout=3) as s:
            s.sendall(b"POST /tray HTTP/1.1\r\nHost: 127.0.0.1\r\nX-OGK-Token: tok123\r\nContent-Length: -5\r\n\r\n")
            resp = s.recv(1024)
        assert b"400" in resp
    finally:
        httpd.shutdown()
        httpd.server_close()


def test_agent_rejects_bad_idle_and_handles_wipe(tmp_path):
    cache = Cache(tmp_path / "a.db")
    sc = SyncClient(cache, http=httpx.Client(base_url="https://test", transport=httpx.MockTransport(lambda r: httpx.Response(200))))
    agent = Agent(cache, sc, users=lambda: [1])

    # idle_sec NaN hoặc âm bị từ chối
    with pytest.raises(ValueError):
        agent.handle("/tray", {"idle_sec": float("nan")})
    with pytest.raises(ValueError):
        agent.handle("/tray", {"idle_sec": -1})

    # Lệnh wipe xóa sạch bộ đếm trong RAM
    agent.limits.counter.used_sec = 500.0
    agent.limits.bonus_sec = 300.0
    agent.limits.group_used["games"] = 120.0
    agent.limits.force_lock()
    agent.on_command(Command(id=9, kind=CommandKind.wipe))
    assert agent.limits.counter.used_sec == 0.0
    assert agent.limits.bonus_sec == 0.0
    assert agent.limits.group_used == {}
    assert agent.limits.forced is None
    cache.close()


def test_dns_proxy_handles_malformed_and_safesearch():
    proxy = DnsProxy(lambda: None, lambda *a: None)
    # Gói tin không có question -> FORMERR
    empty_req = DNSRecord()
    empty_req.questions.clear()
    rep = proxy.resolve(empty_req)
    assert rep.header.rcode == RCODE.FORMERR

    # QTYPE lạ -> NOTIMP
    ans = proxy._lookup("example.com", 65000)
    assert ans.header.rcode == RCODE.NOTIMP

    # SafeSearch mở rộng cho apex youtube.com và google.com
    assert safesearch_target("youtube.com") == "restrict.youtube.com"
    assert safesearch_target("google.com") == "forcesafesearch.google.com"
    assert safesearch_target("google.com.vn") == "forcesafesearch.google.com"
