"""Windows Service (pywin32) + vòng lặp chính của agent.

Mỗi giây: Limits (giờ/lịch) + AppControl; mỗi 60 giây: heartbeat + đẩy sự kiện; WebSocket nhận lệnh khẩn.
Service chạy ở session 0 nên không tự khóa màn hình được (LockWorkStation chỉ chạy trong phiên người dùng):
tray hỏi /tray mỗi giây, thấy `lock` thì hiện lý do rồi khóa phiên.
Không ẩn: service có tên, mô tả rõ, gỡ được bằng uninstall.ps1 (cần mật khẩu phụ huynh).
"""
import json
import logging
import math
import queue
import sys
import threading
import time
from datetime import date, datetime
from pathlib import Path

if __package__ in (None, ""):  # PythonService.exe nạp file này như module rời: thêm agent/ và gốc repo vào path
    sys.path[:0] = [str(Path(__file__).resolve().parents[1]), str(Path(__file__).resolve().parents[2])]

import psutil

from ogk_agent import localapi
from ogk_agent.appcontrol import AppControl, _foreground as _win_foreground
from ogk_agent.cache import Cache, secure_dir
from ogk_agent.clock import Clock
from ogk_agent.config import DATA_DIR, LOCAL_API_PORT, LOCAL_TOKEN_FILE, SERVER_URL
from ogk_agent.events import make_event
from ogk_agent.limits import Limits
from ogk_agent.sync_client import SyncClient
from shared.constants import HEARTBEAT_SEC
from shared.schemas import Action, Command, CommandKind, EventType, Policy

log = logging.getLogger("ogk")
TAMPER = EventType.clock_tamper
TRAY_TIMEOUT_SEC = 10


def effective_policy(policy: Policy, blocked_groups: list[str]) -> Policy:
    """Nhóm hết ngân sách thì app trong nhóm bị chặn như luật thường."""
    if not blocked_groups:
        return policy
    if policy.app_mode == Action.allow:  # danh sách chặn: bỏ group -> thành luật chặn
        rules = [r.model_copy(update={"group": None}) if r.group in blocked_groups else r for r in policy.app_rules]
    else:  # danh sách cho phép: rút app của nhóm khỏi danh sách
        rules = [r for r in policy.app_rules if r.group not in blocked_groups]
    return policy.model_copy(update={"app_rules": rules})


class Agent:
    def __init__(self, cache, sync: SyncClient, clock: Clock | None = None, appctl: AppControl | None = None,
                 users=psutil.users):
        self.cache, self.sync, self.users = cache, sync, users
        self.clock = clock or Clock()
        self.appctl = appctl or AppControl(self.emit, foreground=self._foreground)
        day = cache.get("used_day")
        self.limits = Limits(float(cache.get("used_sec") or 0), date.fromisoformat(day) if day else None)
        self.limits.bonus_sec = float(cache.get("bonus_sec") or 0)
        try:
            self.limits.group_used = {str(k): float(v) for k, v in json.loads(cache.get("group_used") or "{}").items()}
        except (ValueError, TypeError):
            self.limits.group_used = {}
        forced_raw = cache.get("forced")
        self.limits.forced = forced_raw == "1" if forced_raw in ("0", "1") else None
        self.lock = threading.RLock()  # tick, lệnh WebSocket, localapi chạy ở các luồng khác nhau
        self._sync_lock = threading.Lock()
        self.tray = {"idle_sec": 0.0, "session_locked": False, "fg_pid": 0, "seen": 0.0}
        self.blocked: list[dict] = []  # app vừa bị chặn, chờ tray hiện cửa sổ lý do (NT4)
        self.locked, self.reason, self.remaining = False, "", 0.0
        self.fail_open = False
        self.sync_soon = False
        self.stop_event = threading.Event()
        self._ticks = 0

    def _foreground(self):
        """Service ở session 0 không thấy cửa sổ của trẻ: dùng pid cửa sổ trước do tray báo lên.
        Không có tray (chạy `python -m ogk_agent run` trong phiên người dùng) thì tự hỏi Windows."""
        pid = self.tray["fg_pid"]
        if not pid or time.monotonic() - self.tray["seen"] >= TRAY_TIMEOUT_SEC:
            return _win_foreground()
        try:
            p = psutil.Process(pid)
            return pid, p.name(), p.exe()
        except (psutil.Error, OSError):
            return None

    # ---- sự kiện ----
    def emit(self, type: EventType, subject: str, duration: int = 0) -> None:
        p = self.sync.policy
        if p is None or not self.sync.device_id:
            return  # chưa ghép đôi: không có ai để báo
        self.cache.enqueue(make_event(type, subject, device_id=self.sync.device_id, child_id=p.child_id,
                                      policy_id=p.version, duration_sec=int(duration),
                                      ts=int(self.clock.trusted_now())))

    # ---- mỗi giây ----
    def tick(self, dt: float) -> None:
        p = self.sync.policy
        if p is None:
            return
        with self.lock:
            if self.clock.tampered() and TAMPER:
                self.emit(TAMPER, "clock")
            now_wall = datetime.fromtimestamp(self.clock.trusted_now())
            tray_alive = time.monotonic() - self.tray["seen"] < TRAY_TIMEOUT_SEC
            # Không tray: vẫn đếm nếu có người đăng nhập (giết tray không được thêm giờ); không ai đăng nhập thì thôi.
            session_locked = self.tray["session_locked"] if tray_alive else not self.users()
            idle = self.tray["idle_sec"] if tray_alive else 0.0
            d = self.limits.tick(now_wall, dt, session_locked, idle, p, self.appctl.foreground_group(p))
            for ev in d.events:
                self.emit(*ev)
            fail_open = self.sync.offline_expired(now=self.clock.trusted_now())
            if fail_open and not self.fail_open:
                self.emit(EventType.agent_status, "offline_fail_open")
            self.fail_open = fail_open
            self.locked = d.lock and not fail_open  # fail-open: bỏ khóa giờ/lịch, vẫn chặn app + DNS
            self.reason, self.remaining = d.reason, d.remaining_sec
            for name, why in self.appctl.scan(effective_policy(p, d.blocked_groups)):
                self.blocked.append({"subject": name, "reason": why})
            self.appctl.stop() if self.locked or session_locked else self.appctl.track()
            self._ticks += 1
            if self._ticks % 10 == 0:
                self.save_counters()

    def save_counters(self) -> None:
        self.cache.set("used_sec", str(int(self.limits.counter.used_sec)))
        self.cache.set("bonus_sec", str(int(self.limits.bonus_sec)))
        self.cache.set("group_used", json.dumps({k: int(v) for k, v in self.limits.group_used.items()}))
        if self.limits.forced is None:
            self.cache.set("forced", "")
        else:
            self.cache.set("forced", "1" if self.limits.forced else "0")
        if self.limits.day:
            self.cache.set("used_day", self.limits.day.isoformat())

    # ---- mỗi 60 giây ----
    def do_sync(self) -> None:
        if not self._sync_lock.acquire(blocking=False):
            return
        try:
            now_ts = self.clock.trusted_now()
            reply, cmds = self.sync.sync(int(self.limits.counter.used_sec), self.locked, now=now_ts,
                                         bonus_sec=int(self.limits.bonus_sec),
                                         open_sec=int(self.limits.open_sec) if self.limits.forced is None else 0)
            if reply and self.clock.check_server(reply.server_ts) and TAMPER:
                self.emit(TAMPER, "clock")
            for c in cmds:
                self.on_command(c)
        finally:
            self._sync_lock.release()

    def on_command(self, cmd: Command) -> None:
        """Lệnh đã qua SyncClient.accept (không lặp, wipe đã xóa bộ đệm)."""
        with self.lock:
            if cmd.kind == CommandKind.lock:
                self.limits.force_lock()
            elif cmd.kind == CommandKind.unlock:
                self.limits.force_unlock()
            elif cmd.kind == CommandKind.add_time:
                self.limits.add_time(cmd.minutes or 15)
            elif cmd.kind == CommandKind.wipe:
                self.limits.counter.used_sec = 0.0
                self.limits.bonus_sec = self.limits.open_sec = 0.0
                self.limits.group_used.clear()
                self.limits.forced = None
                self.limits._group_blocked.clear()
                self.limits._warned.clear()
                self.save_counters()
            self.sync_soon = True
            log.info("Lệnh %s", cmd.kind.value)

    # ---- kênh tray (localapi) ----
    def handle(self, path: str, body: dict) -> dict:
        if path == "/tray":
            idle = float(body.get("idle_sec", 0))
            if not math.isfinite(idle) or idle < 0:
                raise ValueError("idle_sec không hợp lệ")
            with self.lock:
                self.tray = {"idle_sec": idle,
                             "session_locked": bool(body.get("session_locked")),
                             "fg_pid": int(body.get("fg_pid") or 0), "seen": time.monotonic()}
                blocked, self.blocked = self.blocked, []
                p = self.sync.policy
                return {"enrolled": self.sync.enrolled, "lock": self.locked, "reason": self.reason,
                        "remaining_sec": int(self.remaining), "fail_open": self.fail_open, "blocked": blocked,
                        "author": p.rule_author if p else ""}
        if path == "/request":
            return self.sync.send_request(body.get("kind", ""), body.get("subject", ""), body.get("note", ""))
        if path == "/child-link":
            return {"url": self.sync.child_link()}
        if path == "/stop":
            # NT1: tray không hiện được biểu tượng -> agent tự dừng, có ghi sự kiện cảnh báo phụ huynh.
            self.emit(EventType.agent_status, "tray_missing")
            self.stop_event.set()
            return {"ok": True}
        raise KeyError(path)

    # ---- vòng lặp ----
    def run(self) -> None:
        stoppers = []
        dq: queue.SimpleQueue = queue.SimpleQueue()  # DNS chạy luồng riêng; ghép vào sự kiện ở luồng chính
        try:
            from ogk_agent.dns_proxy import BlockPage, DnsProxy
            f = DATA_DIR / "upstream_dns.txt"  # install.ps1 lưu DNS gốc của máy trước khi đổi về 127.0.0.1
            ip = (f.read_text().split() if f.exists() else []) or ["1.1.1.1"]
            try:
                dns = DnsProxy(lambda: self.sync.policy, lambda *e: dq.put(e), upstream=(ip[0], 53))
                dns.start()
                stoppers.append(dns.stop)
            except OSError as e:
                log.warning("Không mở được DNS proxy (cổng 53): %s", e)
            try:
                bp = BlockPage(SERVER_URL)
                bp.start()
                stoppers.append(bp.stop)
            except OSError as e:
                log.warning("Không mở được trang chặn (cổng 80): %s", e)
        except Exception as e:
            log.warning("Lỗi khởi tạo DNS/BlockPage: %s", e)
        httpd = localapi.serve(self.handle, localapi.new_token(LOCAL_TOKEN_FILE), LOCAL_API_PORT)
        stoppers.append(httpd.shutdown)
        threading.Thread(target=self.sync.ws_loop, args=(self.on_command, self.stop_event), daemon=True).start()
        last, next_sync = time.monotonic(), 0.0
        while not self.stop_event.wait(1):
            now = time.monotonic()
            if self.sync_soon:  # vừa nhận lệnh: báo kết quả ngay sau nhịp tick này, không chờ đủ 60 giây
                self.sync_soon, next_sync = False, 0.0
            self.tick(now - last)
            last = now
            while not dq.empty():
                self.emit(*dq.get())
            if now >= next_sync:
                threading.Thread(target=self.do_sync, daemon=True).start()
                next_sync = now + HEARTBEAT_SEC
        self.appctl.stop()
        self.save_counters()
        try:
            self.sync.push_events()
        except Exception:
            pass  # đẩy ở lần chạy sau
        for stop in stoppers:
            stop()


def build_agent() -> Agent:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    secure_dir(DATA_DIR)
    cache = Cache(DATA_DIR / "cache.db")
    return Agent(cache, SyncClient(cache))


try:
    import servicemanager
    import win32service
    import win32serviceutil
except ImportError:  # máy test không có pywin32
    win32serviceutil = None

if win32serviceutil:
    class OgkService(win32serviceutil.ServiceFramework):
        _svc_name_ = "OgkAgent"
        _svc_display_name_ = "OpenGuard Kids Agent"
        _svc_description_ = "Quản lý thời gian dùng máy của trẻ (OpenGuard Kids). Gỡ bằng agent\\uninstall.ps1."

        def __init__(self, args):
            super().__init__(args)
            self.agent: Agent | None = None

        def SvcStop(self):
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            if self.agent:
                self.agent.stop_event.set()

        def SvcShutdown(self):
            if self.agent:
                self.agent.stop_event.set()

        def SvcDoRun(self):
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            logging.basicConfig(filename=DATA_DIR / "agent.log", level=logging.INFO,
                                format="%(asctime)s %(levelname)s %(message)s", encoding="utf-8")
            servicemanager.LogInfoMsg("OpenGuard Kids Agent khởi động")
            self.agent = build_agent()
            self.agent.run()


if __name__ == "__main__":
    if not win32serviceutil:
        sys.exit("Cần pywin32 để cài service")
    win32serviceutil.HandleCommandLine(OgkService)
