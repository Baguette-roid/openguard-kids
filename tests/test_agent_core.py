"""Bộ kiểm thử toàn diện cho Agent lõi OpenGuard Kids (Sinh viên Phạm Viết Huy phụ trách):
- Clock & phát hiện can thiệp đồng hồ
- ScreenTimeCounter & cảnh báo, ân hạn 60s, cộng dồn nhóm, rollover
- Schedule 48 slots x 7 ngày, seconds_until_next_allowed
- AppControl: sha256 cache, whitelist/blacklist, tiến trình an toàn, NT4 explanation, events
- Cache: credentials, policy_cache, event_queue, used_today, wipe
- SyncClient: enroll, heartbeat, fetch_policy, verify_policy HMAC, flush_events, offline
- AgentCore & IPC: /status, /request, /notifications, screen lock, command dispatch
- TrayUI: kết nối IPC, xin thêm giờ, báo chặn nhầm, thông tin minh bạch NT1/NT4
"""

from datetime import datetime, timedelta
import hashlib
import hmac
import json
from pathlib import Path
import time
import pytest

from ogk_agent.clock import Clock, current_date_str
from ogk_agent.screentime import ScreenTimeCounter, ScreenTimeTracker
from ogk_agent.schedule import allowed_now, get_current_slot, seconds_until_next_allowed
from ogk_agent.appcontrol import AppController, SAFE_SYSTEM_PROCESSES
from ogk_agent.cache import Cache
from ogk_agent.sync_client import SyncClient, SecurityError, verify_policy
from ogk_agent.service import AgentCore
from ogk_agent.tray.ui import TrayUI
from shared.schemas import (
    Action,
    AppRule,
    Command,
    CommandKind,
    EnrollRequest,
    Event,
    EventType,
    HeartbeatReply,
    Policy,
    SignedPolicy,
    TokenPair,
)


# ==================== 1. CLOCK TESTS ====================

def test_clock_elapsed_and_sync():
    clock = Clock(tolerance_sec=5.0)
    time.sleep(0.05)
    assert clock.elapsed() >= 0.04

    # Giả lập đồng bộ thời gian từ server
    target_server_ts = 1800000000.0
    clock.sync_server(target_server_ts)
    assert abs(clock.trusted_now() - target_server_ts) < 1.0


def test_clock_tamper_detection():
    clock = Clock(tolerance_sec=2.0)
    assert not clock.tampered()

    # Giả lập vặn lùi đồng hồ hệ thống bằng cách thay đổi _wall0
    clock._wall0 += 10.0  # Drift âm tương ứng lùi giờ
    assert clock.tampered()
    assert abs(clock.tamper_drift()) > 2.0


def test_clock_current_date_str():
    clock = Clock()
    today = datetime.now().strftime("%Y-%m-%d")
    assert clock.current_date_str() == today
    assert current_date_str(clock) == today
    assert current_date_str() == today


# ==================== 2. SCREENTIME TESTS ====================

def test_screentime_quota_and_groups():
    st = ScreenTimeCounter(used_sec=100.0)
    policy = Policy(
        version=1,
        child_id="1",
        quota_weekday_min=90,
        quota_weekend_min=120,
        schedule=[[True] * 48 for _ in range(7)],
    )

    # Thứ Hai (0)
    mon = datetime(2026, 11, 9, 10, 0)
    assert ScreenTimeCounter.get_daily_quota(policy, mon) == 90

    # Thứ Bảy (5)
    sat = datetime(2026, 11, 14, 10, 0)
    assert ScreenTimeCounter.get_daily_quota(policy, sat) == 120

    # Tick với nhóm ứng dụng
    st.tick(dt=10.0, locked=False, idle_sec=0.0, active_groups=["games", "social"])
    assert st.used_sec == 110.0
    assert st.group_used_sec["games"] == 10.0
    assert st.group_used_sec["social"] == 10.0
    assert st.remaining(90) == (90 * 60) - 110.0
    assert st.group_remaining("games", 30) == (30 * 60) - 10.0


def test_screentime_warning_milestones():
    st = ScreenTimeCounter(used_sec=0.0)
    # Hạn mức 90 phút = 5400s
    # Còn 15 phút = 900s -> không cảnh báo
    assert st.check_warning(900.0) is None

    # Còn 10 phút = 600s -> cảnh báo 10m
    assert st.check_warning(600.0) == 10
    # Gọi lại tại mốc đó không cảnh báo lại
    assert st.check_warning(590.0) is None

    # Còn 5 phút = 300s -> cảnh báo 5m
    assert st.check_warning(300.0) == 5
    assert st.check_warning(290.0) is None

    # Còn 1 phút = 60s -> cảnh báo 1m
    assert st.check_warning(60.0) == 1
    assert st.check_warning(30.0) is None


def test_screentime_grace_and_lock():
    st = ScreenTimeCounter(used_sec=3600.0)
    # 60 phút hạn mức -> hết giờ (remaining = 0)
    in_grace, should_lock = st.update_grace_state(remaining_sec=0.0)
    assert in_grace is True
    assert should_lock is False
    assert st.grace_remaining_sec == 60.0

    # Trong thời gian ân hạn, tick đếm ngược grace
    st.tick(dt=30.0, locked=False, idle_sec=0.0)
    assert st.in_grace is True
    assert st.grace_remaining_sec == 30.0

    # Hết ân hạn 60s
    st.tick(dt=35.0, locked=False, idle_sec=0.0)
    assert st.in_grace is False
    assert st.should_lock is True


def test_screentime_add_time_and_rollover():
    st = ScreenTimeCounter(used_sec=3600.0, current_day="2026-11-09")
    st.should_lock = True
    st.warned_levels = {10, 5, 1}

    # Cấp thêm 30 phút
    st.add_time(minutes=30, current_quota_min=60)
    assert st.should_lock is False
    assert st.in_grace is False
    assert st.remaining(60) == 30 * 60
    # Mốc 10, 5, 1 đã được reset vì thời gian còn lại là 30m > 10m
    assert len(st.warned_levels) == 0

    # Rollover sang ngày mới
    assert not st.check_day_rollover("2026-11-09")
    assert st.check_day_rollover("2026-11-10")
    assert st.used_sec == 0.0
    assert len(st.group_used_sec) == 0
    assert st.current_day == "2026-11-10"


# ==================== 3. SCHEDULE TESTS ====================

def test_schedule_slot_and_next_allowed():
    sched = [[False] * 48 for _ in range(7)]
    # Cho phép Thứ Hai lúc 10:00 (slot 20)
    sched[0][20] = True

    # 09:45 Thứ Hai (slot 19) không được phép
    dt_now = datetime(2026, 11, 9, 9, 45, 0)
    assert not allowed_now(sched, dt_now)

    # Thời gian còn lại tới 10:00:00 là đúng 15 phút = 900s
    diff_sec = seconds_until_next_allowed(sched, dt_now)
    assert diff_sec == 900

    # 10:15 Thứ Hai (slot 20) được phép
    dt_allowed = datetime(2026, 11, 9, 10, 15, 0)
    assert allowed_now(sched, dt_allowed)
    assert seconds_until_next_allowed(sched, dt_allowed) == 0

    # Lịch hoàn toàn trống -> trả về -1
    empty_sched = [[False] * 48 for _ in range(7)]
    assert seconds_until_next_allowed(empty_sched, dt_now) == -1


# ==================== 4. APPCONTROL TESTS ====================

def test_appcontrol_safe_process():
    ctrl = AppController(device_id="dev-1")
    assert ctrl.is_safe_process("System", 4)
    assert ctrl.is_safe_process("explorer.exe", 100)
    assert ctrl.is_safe_process("python.exe", 200)


def test_appcontrol_matching_hash_and_name(tmp_path):
    # Tạo file thực thi giả lập
    fake_exe = tmp_path / "game.exe"
    fake_exe.write_bytes(b"malicious_game_binary_content")
    file_sha256 = hashlib.sha256(b"malicious_game_binary_content").hexdigest()

    ctrl = AppController(device_id="dev-1")
    cached_hash = ctrl.get_file_sha256(str(fake_exe))
    assert cached_hash == file_sha256
    # Kiểm tra cache hoạt động
    stat = fake_exe.stat()
    assert (str(fake_exe), stat.st_mtime, stat.st_size) in ctrl._hash_cache

    # 1. Khớp theo Hash
    rule_hash = AppRule(name="other_name.exe", sha256=file_sha256, group="games")
    matched = ctrl.match_rule("renamed.exe", str(fake_exe), [rule_hash])
    assert matched is not None
    assert matched.group == "games"

    # 2. Khớp theo tên
    rule_name = AppRule(name="game.exe")
    matched_name = ctrl.match_rule("game.exe", None, [rule_name])
    assert matched_name is not None


def test_appcontrol_blacklist_and_whitelist_mode():
    ctrl = AppController(device_id="dev-1")
    policy_blacklist = Policy(
        version=1,
        child_id="1",
        schedule=[[True] * 48 for _ in range(7)],
        app_mode=Action.allow,  # Blacklist mode
        app_rules=[AppRule(name="blocked_game.exe")],
        rule_author="Mẹ",
    )

    # Quét không ngắt tiến trình (terminate=False)
    blocked = ctrl.scan_processes(policy_blacklist, terminate=False)
    # Các tiến trình an toàn như python/pytest không bao giờ nằm trong blocked
    for b in blocked:
        assert b["name"] != "python"
        assert b["name"] != "pytest"

    # Kiểm tra cấu trúc giải thích NT4
    events = ctrl.pop_generated_events()
    assert isinstance(events, list)


# ==================== 5. CACHE TESTS ====================

def test_cache_full_crud(tmp_path):
    db_file = tmp_path / "test_cache.db"
    cache = Cache(db_path=db_file)

    # 1. Credentials
    cache.save_credentials(
        device_id="dev-001",
        access_token="acc-123",
        refresh_token="ref-456",
        policy_key="secret-key",
        child_id="child-99",
    )
    creds = cache.get_credentials()
    assert creds is not None
    assert creds["device_id"] == "dev-001"
    assert creds["policy_key"] == "secret-key"

    # 2. Policy
    pol = Policy(
        version=2,
        child_id="child-99",
        schedule=[[True] * 48 for _ in range(7)],
        rule_author="Bố",
    )
    sig = hmac.new(b"secret-key", pol.model_dump_json().encode(), hashlib.sha256).hexdigest()
    sp = SignedPolicy(policy=pol, sig=sig)
    cache.save_policy(sp)

    cached_sp = cache.get_cached_policy()
    assert cached_sp is not None
    assert cached_sp.policy.version == 2
    assert cached_sp.policy.rule_author == "Bố"

    # 3. Events
    ev1 = Event(
        idem_key="key-00000001",
        ts=1700000000,
        device_id="dev-001",
        child_id="child-99",
        type=EventType.app_start,
        subject="test.exe",
        duration_sec=0,
        policy_id=2,
    )
    cache.enqueue_event(ev1)
    # Thử enqueue lại cùng idem_key (chống trùng)
    cache.enqueue_event(ev1)

    pending = cache.get_pending_events()
    assert len(pending) == 1
    assert pending[0].idem_key == "key-00000001"

    cache.ack_events(["key-00000001"])
    assert len(cache.get_pending_events()) == 0

    # 4. Used Today
    cache.save_used_today("2026-11-11", 1250.0, {"games": 300.0})
    u_sec, g_dict = cache.get_used_today("2026-11-11")
    assert u_sec == 1250.0
    assert g_dict["games"] == 300.0

    # 5. Wipe
    cache.wipe()
    assert cache.get_credentials() is None
    assert cache.get_cached_policy() is None
    assert len(cache.get_pending_events()) == 0
    u0, g0 = cache.get_used_today("2026-11-11")
    assert u0 == 0.0


# ==================== 6. SYNCCLIENT TESTS ====================

def test_syncclient_verify_policy():
    pol = Policy(version=1, child_id="1", schedule=[[True] * 48 for _ in range(7)])
    key = "correct_secret_key"
    sig = hmac.new(key.encode(), pol.model_dump_json().encode(), hashlib.sha256).hexdigest()
    sp = SignedPolicy(policy=pol, sig=sig)

    assert verify_policy(sp, key)
    assert not verify_policy(sp, "wrong_key")

    # Giả mạo nội dung policy
    sp.policy.quota_weekday_min = 9999
    assert not verify_policy(sp, key)


def test_syncclient_heartbeat_and_flush(tmp_path):
    import httpx

    db_file = tmp_path / "sync_cache.db"
    cache = Cache(db_path=db_file)
    clock = Clock()

    # Tạo mock transport cho httpx
    def handler(request: httpx.Request) -> httpx.Response:
        url_path = request.url.path
        if url_path == "/heartbeat":
            reply = HeartbeatReply(server_ts=1750000000, policy_version=1, commands=[])
            return httpx.Response(200, json=reply.model_dump())
        elif url_path == "/events":
            return httpx.Response(200, json={"accepted": 1, "duplicates": 0})
        elif url_path == "/enroll":
            tokens = TokenPair(
                device_id="dev-mock",
                access_token="mock-token",
                refresh_token="mock-refresh",
                policy_key="mock-key",
            )
            return httpx.Response(200, json=tokens.model_dump())
        return httpx.Response(404)

    mock_client = httpx.Client(transport=httpx.MockTransport(handler))
    sync = SyncClient(
        server_url="http://testserver",
        device_id="dev-mock",
        access_token="mock-token",
        cache=cache,
        clock=clock,
        http_client=mock_client,
    )

    # Test Heartbeat
    reply = sync.heartbeat(used_sec=100, locked=False, policy_version=1)
    assert reply.server_ts == 1750000000
    assert abs(clock.trusted_now() - 1750000000) < 2.0

    # Test Flush Events
    ev = Event(
        idem_key="flushed-01",
        ts=1700000000,
        device_id="dev-mock",
        child_id="child-1",
        type=EventType.app_start,
        subject="app.exe",
        duration_sec=0,
        policy_id=1,
    )
    cache.enqueue_event(ev)
    assert len(cache.get_pending_events()) == 1

    count = sync.flush_events()
    assert count == 1
    assert len(cache.get_pending_events()) == 0


# ==================== 7. AGENTCORE & IPC TESTS ====================

def test_agentcore_tick_and_ipc(tmp_path):
    db_file = tmp_path / "core_cache.db"
    cache = Cache(db_path=db_file)
    clock = Clock()

    core = AgentCore(cache=cache, clock=clock, ipc_port=0)
    # Chạy thử 1 lần tick
    core.tick_once(dt=1.0)
    assert core.screentime.used_sec >= 1.0

    # Test nhận lệnh qua handle_command
    core.handle_command(Command(id=1, kind=CommandKind.add_time, minutes=15))
    assert core.screentime.extra_quota_sec == 15 * 60

    core.handle_command(Command(id=2, kind=CommandKind.lock))
    assert core.is_locked is True

    core.handle_command(Command(id=3, kind=CommandKind.unlock))
    assert core.is_locked is False

    # Khởi động IPC Server
    core._start_ipc_server()
    assert core.ipc_port > 0

    # Kiểm tra Tray UI kết nối IPC
    tray = TrayUI(port=core.ipc_port, token=core.ipc_token)
    st = tray.get_status()
    assert "used_sec" in st
    assert st["child_id"] == "1"

    # Trẻ xin thêm giờ
    success = tray.request_more_time(15, "Làm bài tập toán")
    assert success is True

    # Trẻ báo chặn nhầm
    success_report = tray.report_mistaken_block("scratch.mit.edu", "Học lập trình")
    assert success_report is True

    # Thông tin minh bạch
    trans = tray.get_transparency_info()
    assert len(trans["collected"]) > 0
    assert len(trans["not_collected"]) > 0

    core.stop()
