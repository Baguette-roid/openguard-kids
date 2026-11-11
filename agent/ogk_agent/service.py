"""Dịch vụ nền tảng Agent (Service & AgentCore):
- Chạy dưới dạng Windows Service (LocalSystem qua pywin32) hoặc Standalone Runner độc lập nền tảng.
- Vòng lặp tick_loop (1s): kiểm tra tamper, tính quota, ân hạn (grace 60s), khóa màn hình (LockWorkStation),
  quét tiến trình (AppControl), cập nhật bộ đếm và lưu SQLite cache.
- Vòng lặp sync_loop (60s): gửi Heartbeat, đẩy sự kiện flush_events, tải chính sách mới.
- Máy chủ IPC cục bộ (Local IPC Server trên 127.0.0.1) phục vụ giao tiếp an toàn với Tray UI
  (cung cấp /status, /request, /notifications).
"""

import ctypes
from datetime import datetime
import http.server
import json
import logging
import os
from pathlib import Path
import platform
import secrets
import sys
import threading
import time
from typing import Any
import uuid

from ogk_agent.appcontrol import AppController
from ogk_agent.cache import Cache
from ogk_agent.clock import Clock
from ogk_agent.config import DATA_DIR, SERVER_URL
from ogk_agent.schedule import allowed_now, seconds_until_next_allowed
from ogk_agent.screentime import ScreenTimeCounter
from ogk_agent.sync_client import SyncClient
from shared.constants import GRACE_SEC, HEARTBEAT_SEC, IDLE_LIMIT_SEC, WARN_MINUTES
from shared.schemas import Command, CommandKind, Event, EventType, Policy, SignedPolicy

logger = logging.getLogger(__name__)


def get_system_idle_seconds() -> float:
    """Đo thời gian rảnh (idle time) của người dùng kể từ lần thao tác bàn phím/chuột gần nhất."""
    if platform.system() == "Windows":
        try:
            class LASTINPUTINFO(ctypes.Structure):
                _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]

            lii = LASTINPUTINFO()
            lii.cbSize = ctypes.sizeof(LASTINPUTINFO)
            if ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii)):
                millis = ctypes.windll.kernel32.GetTickCount() - lii.dwTime
                return max(0.0, millis / 1000.0)
        except Exception as e:
            logger.debug(f"Không thể lấy idle time qua Win32: {e}")
    return 0.0


def lock_workstation() -> bool:
    """Thực hiện khóa màn hình hệ thống Windows."""
    if platform.system() == "Windows":
        try:
            return bool(ctypes.windll.user32.LockWorkStation())
        except Exception as e:
            logger.error(f"Lỗi gọi LockWorkStation: {e}")
            return False
    else:
        logger.info("[MockLock] Hệ thống đang bị khóa (trên hệ điều hành non-Windows)")
        return True


class AgentCore:
    """Bộ điều phối trung tâm của OpenGuard Kids Agent."""

    def __init__(
        self,
        cache: Cache | None = None,
        clock: Clock | None = None,
        sync_client: SyncClient | None = None,
        policy: Policy | None = None,
        device_id: str = "dev-default",
        ipc_port: int = 0,
    ) -> None:
        self.device_id: str = device_id
        self.cache: Cache = cache or Cache()
        self.clock: Clock = clock or Clock()

        # Tải thông tin credentials từ cache
        creds = self.cache.get_credentials()
        if creds:
            self.device_id = creds["device_id"]

        self.sync_client: SyncClient = sync_client or SyncClient(
            cache=self.cache,
            clock=self.clock,
            device_id=self.device_id,
        )
        self.app_controller: AppController = AppController(device_id=self.device_id)

        # Khởi tạo hoặc tải Policy
        cached_sp = self.cache.get_cached_policy()
        if policy is not None:
            self.policy: Policy = policy
        elif cached_sp is not None:
            self.policy = cached_sp.policy
        else:
            # Policy mặc định ban đầu
            self.policy = Policy(
                version=1,
                child_id="1",
                quota_weekday_min=90,
                quota_weekend_min=120,
                schedule=[[True] * 48 for _ in range(7)],
                rule_author="Phụ huynh",
            )

        # Khởi tạo ScreenTimeCounter từ cache ngày hôm nay
        today_str = self.clock.current_date_str()
        used_sec, group_used = self.cache.get_used_today(today_str)
        self.screentime: ScreenTimeCounter = ScreenTimeCounter(
            used_sec=used_sec,
            group_used_sec=group_used,
            current_day=today_str,
        )

        self.is_locked: bool = False
        self.mock_locked: bool = False
        self.lock_reason: str = ""

        # Quản lý thông báo cho Tray UI
        self._notifications: list[dict] = []
        self._notifications_lock = threading.Lock()

        # IPC Server
        self.ipc_token: str = secrets.token_hex(16)
        self.ipc_port: int = ipc_port
        self._ipc_server: http.server.HTTPServer | None = None
        self._ipc_thread: threading.Thread | None = None

        # Trạng thái chạy vòng lặp
        self._running: bool = False
        self._tick_thread: threading.Thread | None = None
        self._sync_thread: threading.Thread | None = None

    def add_notification(self, title: str, message: str, level: str = "info") -> None:
        """Thêm thông báo cho Tray UI hiển thị."""
        with self._notifications_lock:
            self._notifications.append(
                {
                    "id": str(uuid.uuid4()),
                    "title": title,
                    "message": message,
                    "level": level,
                    "ts": int(self.clock.trusted_now()),
                }
            )

    def get_and_clear_notifications(self) -> list[dict]:
        """Lấy và làm trống danh sách thông báo."""
        with self._notifications_lock:
            notes = list(self._notifications)
            self._notifications.clear()
            return notes

    def enqueue_event(
        self,
        event_type: EventType,
        subject: str,
        duration_sec: int = 0,
    ) -> None:
        """Tạo và đưa sự kiện vào cache hàng đợi."""
        now_ts = int(self.clock.trusted_now())
        event = Event(
            idem_key=f"ev_{now_ts}_{uuid.uuid4().hex[:12]}",
            ts=now_ts,
            device_id=self.device_id,
            child_id=self.policy.child_id,
            type=event_type,
            subject=subject,
            duration_sec=duration_sec,
            policy_id=self.policy.version,
        )
        self.cache.enqueue_event(event)

    def lock_screen(self, reason: str = "") -> None:
        """Kích hoạt khóa màn hình."""
        self.is_locked = True
        self.mock_locked = True
        self.lock_reason = reason
        lock_workstation()

    def unlock_screen(self) -> None:
        """Mở khóa màn hình."""
        self.is_locked = False
        self.mock_locked = False
        self.lock_reason = ""
        self.screentime.should_lock = False
        self.screentime.in_grace = False
        self.screentime.grace_remaining_sec = float(GRACE_SEC)

    def handle_command(self, cmd: Command) -> None:
        """Xử lý lệnh từ máy chủ (nhịp tim hoặc WebSocket)."""
        logger.info(f"Thực thi lệnh từ server: {cmd.kind} (minutes={cmd.minutes})")
        if cmd.kind == CommandKind.lock:
            self.lock_screen("Phụ huynh ra lệnh khóa ngay lập tức")
            self.enqueue_event(EventType.locked, subject="remote_lock")
        elif cmd.kind == CommandKind.unlock:
            self.unlock_screen()
            self.enqueue_event(EventType.override_granted, subject="remote_unlock")
        elif cmd.kind == CommandKind.add_time:
            self.screentime.add_time(cmd.minutes)
            self.unlock_screen()
            self.add_notification(
                "Được cấp thêm giờ",
                f"Phụ huynh đã cấp thêm cho bạn {cmd.minutes} phút sử dụng!",
                level="success",
            )
            self.enqueue_event(
                EventType.override_granted,
                subject=f"add_{cmd.minutes}m",
                duration_sec=cmd.minutes * 60,
            )

    # ==================== TICK LOOP (1s) ====================

    def tick_once(self, dt: float = 1.0) -> None:
        """Thực hiện một chu kỳ kiểm tra (mỗi 1 giây)."""
        now_dt = self.clock.trusted_datetime()
        today_str = self.clock.current_date_str()

        # 1. Kiểm tra can thiệp đồng hồ hệ thống
        if self.clock.tampered():
            drift = self.clock.tamper_drift()
            logger.warning(f"Phát hiện can thiệp đồng hồ hệ thống! Độ lệch: {drift:.1f}s")
            self.enqueue_event(
                EventType.quota_warning,
                subject=f"clock_tampered_drift_{int(drift)}",
            )

        # 2. Kiểm tra sang ngày mới (rollover)
        if self.screentime.check_day_rollover(today_str):
            logger.info(f"Đã sang ngày mới: {today_str}. Khởi tạo lại hạn mức.")
            self.unlock_screen()
            self.cache.save_used_today(today_str, 0.0, {})

        # 3. Kiểm tra thời khóa biểu (Schedule)
        is_sched_allowed = allowed_now(self.policy.schedule, now_dt)

        # 4. Kiểm tra hạn mức thời gian dùng máy (Screentime Quota)
        quota_min = ScreenTimeCounter.get_daily_quota(self.policy, now_dt)
        remaining_sec = self.screentime.remaining(quota_min)

        # Kiểm tra phát cảnh báo các mốc 10, 5, 1 phút
        warn_min = self.screentime.check_warning(remaining_sec)
        if warn_min is not None:
            self.add_notification(
                "Sắp hết giờ sử dụng máy",
                f"Thời gian sử dụng máy tính của bạn chỉ còn {warn_min} phút!",
                level="warning",
            )
            self.enqueue_event(
                EventType.quota_warning,
                subject=f"{warn_min}m",
                duration_sec=int(remaining_sec),
            )

        # 5. Xử lý ân hạn và trạng thái khóa
        should_lock = False
        reason = ""

        if not is_sched_allowed:
            should_lock = True
            reason = "Ngoài khung giờ được phép sử dụng máy tính"
        else:
            in_grace, quota_should_lock = self.screentime.update_grace_state(remaining_sec)
            if in_grace:
                g_rem = int(self.screentime.grace_remaining_sec)
                if g_rem in (60, 30, 10):
                    self.add_notification(
                        "Thời gian ân hạn",
                        f"Đã hết giờ! Bạn còn {g_rem} giây để lưu bài tập trước khi máy khóa.",
                        level="warning",
                    )
            if quota_should_lock:
                should_lock = True
                reason = "Đã hết hạn mức thời gian sử dụng trong ngày"

        if should_lock and not self.is_locked:
            self.lock_screen(reason=reason)
            self.enqueue_event(EventType.locked, subject=reason)
        elif not should_lock and self.is_locked and not self.mock_locked:
            self.unlock_screen()

        # 6. Quét tiến trình (AppControl)
        self.app_controller.device_id = self.device_id
        blocked_explanations = self.app_controller.scan_processes(self.policy, terminate=True)
        for be in blocked_explanations:
            self.add_notification(
                f"Ứng dụng {be['name']} bị chặn",
                f"{be['reason']} (Chính sách v{be['policy_version']})",
                level="error",
            )

        # Đưa các sự kiện do AppController sinh ra vào cache
        for ev in self.app_controller.pop_generated_events():
            self.cache.enqueue_event(ev)

        # 7. Cộng dồn thời gian dùng máy
        active_groups = self.app_controller.get_active_groups()
        idle_sec = get_system_idle_seconds()
        self.screentime.tick(
            dt=dt,
            locked=self.is_locked,
            idle_sec=idle_sec,
            active_groups=active_groups,
        )

        # 8. Lưu định kỳ thời gian đã dùng vào cache
        self.cache.save_used_today(
            today_str,
            self.screentime.used_sec,
            self.screentime.group_used_sec,
        )

    def run_tick_loop(self) -> None:
        """Vòng lặp chạy mỗi giây."""
        while self._running:
            start = time.monotonic()
            try:
                self.tick_once(1.0)
            except Exception as e:
                logger.error(f"Lỗi trong tick_once: {e}")
            elapsed = time.monotonic() - start
            time.sleep(max(0.1, 1.0 - elapsed))

    # ==================== SYNC LOOP (60s) ====================

    def sync_once(self) -> None:
        """Thực hiện một lần đồng bộ định kỳ."""
        today_str = self.clock.current_date_str()
        used_sec = int(self.screentime.used_sec)

        # Gửi Heartbeat
        reply = self.sync_client.heartbeat(
            used_sec=used_sec,
            locked=self.is_locked,
            policy_version=self.policy.version,
        )

        # Xử lý các lệnh phản hồi từ Heartbeat
        for cmd in reply.commands:
            self.handle_command(cmd)

        # Kiểm tra cập nhật chính sách từ cache nếu sync_client vừa tải về
        cached_sp = self.cache.get_cached_policy()
        if cached_sp and cached_sp.policy.version > self.policy.version:
            logger.info(f"Áp dụng chính sách phiên bản mới: v{cached_sp.policy.version}")
            self.policy = cached_sp.policy

        # Đẩy sự kiện
        self.sync_client.flush_events()

    def run_sync_loop(self) -> None:
        """Vòng lặp đồng bộ chạy mỗi 60 giây."""
        while self._running:
            try:
                self.sync_once()
            except Exception as e:
                logger.warning(f"Lỗi trong sync_once: {e}")
            # Ngủ 60s có thể ngắt nhanh
            for _ in range(HEARTBEAT_SEC):
                if not self._running:
                    break
                time.sleep(1.0)

    # ==================== IPC SERVER CHO TRAY UI ====================

    def _start_ipc_server(self) -> None:
        """Khởi động máy chủ IPC cục bộ trên 127.0.0.1."""
        core = self

        class IPCHandler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:
                pass  # Tắt log stdout của HTTPServer

            def _check_auth(self) -> bool:
                token = self.headers.get("X-OGK-Token")
                return token == core.ipc_token

            def do_GET(self) -> None:
                if not self._check_auth():
                    self.send_response(401)
                    self.end_headers()
                    self.wfile.write(b'{"error": "Unauthorized"}')
                    return

                if self.path == "/status":
                    now_dt = core.clock.trusted_datetime()
                    quota_min = ScreenTimeCounter.get_daily_quota(core.policy, now_dt)
                    rem_sec = core.screentime.remaining(quota_min)
                    is_allowed = allowed_now(core.policy.schedule, now_dt)
                    next_allowed = seconds_until_next_allowed(core.policy.schedule, now_dt)

                    data = {
                        "used_sec": core.screentime.used_sec,
                        "remaining_sec": rem_sec,
                        "quota_min": quota_min,
                        "locked": core.is_locked,
                        "lock_reason": core.lock_reason,
                        "in_grace": core.screentime.in_grace,
                        "grace_remaining_sec": core.screentime.grace_remaining_sec,
                        "rule_author": core.policy.rule_author,
                        "policy_version": core.policy.version,
                        "is_sched_allowed": is_allowed,
                        "seconds_until_next_allowed": next_allowed,
                        "child_id": core.policy.child_id,
                        "device_id": core.device_id,
                    }
                    body = json.dumps(data).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                elif self.path == "/notifications":
                    notes = core.get_and_clear_notifications()
                    body = json.dumps({"notifications": notes}).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)

                else:
                    self.send_response(404)
                    self.end_headers()

            def do_POST(self) -> None:
                if not self._check_auth():
                    self.send_response(401)
                    self.end_headers()
                    return

                if self.path == "/request":
                    try:
                        length = int(self.headers.get("Content-Length", 0))
                        payload = json.loads(self.rfile.read(length))
                        req_type = payload.get("type", "unlock_request")
                        subject = payload.get("subject", "ask_time")
                        reason = payload.get("reason", "")
                        duration = int(payload.get("minutes", 15)) * 60

                        core.enqueue_event(
                            EventType.unlock_request,
                            subject=f"{subject}:{reason}" if reason else subject,
                            duration_sec=duration,
                        )

                        core.add_notification(
                            "Đã gửi yêu cầu",
                            "Yêu cầu của bạn đã được gửi đến phụ huynh.",
                            level="info",
                        )

                        resp = json.dumps({"ok": True}).encode("utf-8")
                        self.send_response(200)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(resp)))
                        self.end_headers()
                        self.wfile.write(resp)
                    except Exception as e:
                        self.send_response(400)
                        self.end_headers()
                        self.wfile.write(json.dumps({"error": str(e)}).encode("utf-8"))
                else:
                    self.send_response(404)
                    self.end_headers()

        # Lắng nghe trên loopback 127.0.0.1
        self._ipc_server = http.server.HTTPServer(("127.0.0.1", self.ipc_port), IPCHandler)
        self.ipc_port = self._ipc_server.server_port

        # Lưu thông tin port và token vào thư mục DATA_DIR cho Tray UI kết nối
        ipc_info_path = DATA_DIR / "ipc.json"
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            with open(ipc_info_path, "w", encoding="utf-8") as f:
                json.dump({"port": self.ipc_port, "token": self.ipc_token}, f)
        except Exception as e:
            logger.debug(f"Không thể ghi file ipc.json vào ProgramData: {e}")

        self._ipc_thread = threading.Thread(target=self._ipc_server.serve_forever, daemon=True)
        self._ipc_thread.start()
        logger.info(f"Máy chủ IPC đã khởi động trên 127.0.0.1:{self.ipc_port}")

    def start(self) -> None:
        """Bắt đầu chạy toàn bộ dịch vụ Agent."""
        self._running = True
        self._start_ipc_server()

        self._tick_thread = threading.Thread(target=self.run_tick_loop, daemon=True)
        self._tick_thread.start()

        self._sync_thread = threading.Thread(target=self.run_sync_loop, daemon=True)
        self._sync_thread.start()
        logger.info("OpenGuard Kids Agent Core đã bắt đầu chạy.")

    def stop(self) -> None:
        """Dừng dịch vụ Agent an toàn."""
        self._running = False
        if self._ipc_server:
            try:
                self._ipc_server.shutdown()
            except Exception:
                pass
        logger.info("OpenGuard Kids Agent Core đã dừng.")


# ==================== WINDOWS SERVICE WRAPPER ====================

try:
    import win32event
    import win32service
    import win32serviceutil

    class OGKWindowsService(win32serviceutil.ServiceFramework):
        _svc_name_ = "OpenGuardKidsAgent"
        _svc_display_name_ = "OpenGuard Kids Core Agent Service"
        _svc_description_ = (
            "Dịch vụ bảo vệ và quản lý thời gian sử dụng màn hình cho trẻ em OpenGuard Kids."
        )

        def __init__(self, args: Any) -> None:
            super().__init__(args)
            self.hWaitStop = win32event.CreateEvent(None, 0, 0, None)
            self.core = AgentCore()

        def SvcStop(self) -> None:
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            self.core.stop()
            win32event.SetEvent(self.hWaitStop)

        def SvcDoRun(self) -> None:
            self.core.start()
            win32event.WaitForSingleObject(self.hWaitStop, win32event.INFINITE)

except ImportError:
    # Lớp giả định khi chạy trên nền tảng không phải Windows (macOS/Linux)
    class OGKWindowsService:  # type: ignore
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            pass


# StandaloneAgentRunner phục vụ chạy độc lập ngoài service
StandaloneAgentRunner = AgentCore


def main() -> None:
    """CLI quản lý hoặc chạy trực tiếp agent."""
    if len(sys.argv) > 1:
        cmd = sys.argv[1].lower()
        if cmd == "--install":
            print("Cài đặt Windows Service OpenGuard Kids...")
            # win32serviceutil.HandleCommandLine(OGKWindowsService)
            return
        elif cmd == "--remove":
            print("Gỡ bỏ Windows Service OpenGuard Kids...")
            return

    runner = StandaloneAgentRunner()
    runner.start()
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        runner.stop()


if __name__ == "__main__":
    main()
