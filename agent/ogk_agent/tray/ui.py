"""Giao diện khay hệ thống (Tray UI) chạy trong phiên đăng nhập của trẻ:
- NT1: Biểu tượng khay luôn hiển thị trên thanh taskbar (nếu bị tắt hoặc mất kết nối -> cảnh báo).
- Hiển thị thời gian còn lại: '⏱️ Còn lại: X phút'.
- Chức năng tương tác tôn trọng trẻ:
  + 'Xin thêm giờ...' (gửi lý do về dịch vụ để phụ huynh phê duyệt).
  + 'Báo chặn nhầm...' (phản hồi khi web/app học tập bị chặn nhầm).
  + 'Ứng dụng này ghi nhận gì về em...' (màn hình minh bạch dữ liệu thu thập).
- Cửa sổ / thông báo giải thích NT4 khi chặn ứng dụng (tên app, ai đặt luật, lý do).
"""

import json
import logging
import os
from pathlib import Path
import threading
import time
from typing import Any, Callable
import webbrowser

import httpx

from ogk_agent.config import DATA_DIR

logger = logging.getLogger(__name__)


def create_tray_icon_image(size: int = 64, color: str = "#2563EB"):
    """Tạo biểu tượng hình ảnh khiên / đồng hồ thân thiện bằng Pillow."""
    try:
        from PIL import Image, ImageDraw

        image = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        # Vẽ hình tròn nền
        draw.ellipse([(4, 4), (size - 4, size - 4)], fill=color)
        # Vẽ kim đồng hồ màu trắng
        draw.line([(size // 2, size // 2), (size // 2, 14)], fill="white", width=4)
        draw.line([(size // 2, size // 2), (size - 16, size // 2)], fill="white", width=4)
        return image
    except ImportError:
        return None


class TrayUI:
    """Điều khiển giao diện Tray UI trên thanh tác vụ của người dùng."""

    def __init__(
        self,
        port: int | None = None,
        token: str | None = None,
        core: Any = None,
    ) -> None:
        self.core = core
        self.port: int | None = port
        self.token: str | None = token
        self.status: dict[str, Any] = {}
        self.connection_lost: bool = False
        self._running: bool = False
        self._monitor_thread: threading.Thread | None = None
        self._pystray_icon = None

        if self.core is None and (self.port is None or self.token is None):
            self._load_ipc_config()

    def _load_ipc_config(self) -> None:
        """Đọc cổng IPC và token từ file DATA_DIR/ipc.json."""
        ipc_file = DATA_DIR / "ipc.json"
        if ipc_file.exists():
            try:
                with open(ipc_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    self.port = data.get("port")
                    self.token = data.get("token")
            except Exception as e:
                logger.debug(f"Không thể đọc ipc.json: {e}")

    def _get_headers(self) -> dict[str, str]:
        return {"X-OGK-Token": self.token or ""}

    # ==================== IPC API CALLS ====================

    def get_status(self) -> dict[str, Any]:
        """Lấy trạng thái hiện tại từ Service qua IPC."""
        if self.core is not None:
            now_dt = self.core.clock.trusted_datetime()
            quota_min = self.core.screentime.get_daily_quota(self.core.policy, now_dt)
            rem_sec = self.core.screentime.remaining(quota_min)
            return {
                "used_sec": self.core.screentime.used_sec,
                "remaining_sec": rem_sec,
                "quota_min": quota_min,
                "locked": self.core.is_locked,
                "lock_reason": self.core.lock_reason,
                "in_grace": self.core.screentime.in_grace,
                "grace_remaining_sec": self.core.screentime.grace_remaining_sec,
                "rule_author": self.core.policy.rule_author,
                "policy_version": self.core.policy.version,
            }

        if not self.port:
            self._load_ipc_config()
        if not self.port:
            self.connection_lost = True
            return {}

        url = f"http://127.0.0.1:{self.port}/status"
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.get(url, headers=self._get_headers())
                if resp.status_code == 200:
                    self.connection_lost = False
                    self.status = resp.json()
                    return self.status
        except Exception as e:
            self.connection_lost = True
            logger.debug(f"Mất kết nối IPC với Service: {e}")

        return {}

    def get_notifications(self) -> list[dict]:
        """Lấy danh sách thông báo mới từ Service."""
        if self.core is not None:
            return self.core.get_and_clear_notifications()

        if not self.port:
            return []

        url = f"http://127.0.0.1:{self.port}/notifications"
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.get(url, headers=self._get_headers())
                if resp.status_code == 200:
                    return resp.json().get("notifications", [])
        except Exception:
            pass
        return []

    def request_more_time(self, minutes: int = 15, reason: str = "") -> bool:
        """Gửi yêu cầu xin thêm giờ về Service."""
        payload = {
            "type": "unlock_request",
            "subject": "ask_time",
            "minutes": minutes,
            "reason": reason,
        }
        if self.core is not None:
            self.core.enqueue_event(
                event_type="unlock_request",
                subject=f"ask_time:{reason}" if reason else "ask_time",
                duration_sec=minutes * 60,
            )
            return True

        if not self.port:
            return False

        url = f"http://127.0.0.1:{self.port}/request"
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.post(url, json=payload, headers=self._get_headers())
                return resp.status_code == 200
        except Exception as e:
            logger.warning(f"Lỗi gửi yêu cầu xin thêm giờ: {e}")
            return False

    def report_mistaken_block(self, subject: str, reason: str = "") -> bool:
        """Gửi báo cáo ứng dụng hoặc trang web bị chặn nhầm."""
        payload = {
            "type": "unlock_request",
            "subject": f"wrong_block:{subject}",
            "minutes": 0,
            "reason": reason,
        }
        if self.core is not None:
            self.core.enqueue_event(
                event_type="unlock_request",
                subject=f"wrong_block:{subject}:{reason}" if reason else f"wrong_block:{subject}",
                duration_sec=0,
            )
            return True

        if not self.port:
            return False

        url = f"http://127.0.0.1:{self.port}/request"
        try:
            with httpx.Client(timeout=3.0) as client:
                resp = client.post(url, json=payload, headers=self._get_headers())
                return resp.status_code == 200
        except Exception as e:
            logger.warning(f"Lỗi gửi báo cáo chặn nhầm: {e}")
            return False

    def get_transparency_info(self) -> dict[str, Any]:
        """Nội dung minh bạch dữ liệu: 'Ứng dụng này ghi nhận gì về em...'."""
        return {
            "title": "Ứng dụng này ghi nhận gì về em?",
            "collected": [
                "Thời lượng sử dụng máy tính theo từng khung giờ trong ngày.",
                "Tên tiến trình ứng dụng đang mở (ví dụ: msedge.exe, word.exe).",
                "Tên miền chính của trang web truy cập (ví dụ: youtube.com, wikipedia.org - không lưu chi tiết URL riêng tư).",
            ],
            "not_collected": [
                "Không chụp ảnh màn hình của em.",
                "Không ghi âm từ micro hoặc quay video webcam.",
                "Không ghi nhận phím bấm (không theo dõi gõ phím / mật khẩu).",
                "Không đọc nội dung tin nhắn hoặc tài liệu cá nhân.",
            ],
            "privacy_link": "/child/privacy",
        }

    def open_privacy_portal(self) -> None:
        """Mở trang web giải thích minh bạch quyền riêng tư cho trẻ."""
        try:
            webbrowser.open("http://127.0.0.1:8000/child/privacy")
        except Exception as e:
            logger.error(f"Lỗi mở trang minh bạch: {e}")

    # ==================== VÒNG LẶP THEO DÕI ====================

    def _monitor_loop(self) -> None:
        """Kiểm tra trạng thái định kỳ mỗi 2 giây để cập nhật giao diện và thông báo."""
        while self._running:
            try:
                st = self.get_status()
                # Kiểm tra thông báo mới
                notes = self.get_notifications()
                for note in notes:
                    logger.info(f"[Thông báo hiển thị] {note['title']}: {note['message']}")
                    if self._pystray_icon:
                        try:
                            self._pystray_icon.notify(note["message"], note["title"])
                        except Exception:
                            pass
            except Exception as e:
                logger.debug(f"Lỗi vòng lặp giám sát Tray: {e}")

            time.sleep(2.0)

    def start(self, run_pystray: bool = False) -> None:
        """Khởi động Tray UI."""
        self._running = True
        self._monitor_thread = threading.Thread(target=self._monitor_loop, daemon=True)
        self._monitor_thread.start()

        if run_pystray:
            try:
                import pystray

                image = create_tray_icon_image()
                if image is None:
                    return

                def on_ask_time(icon: Any, item: Any) -> None:
                    self.request_more_time(15, "Em cần thêm thời gian làm bài tập")

                def on_report_wrong(icon: Any, item: Any) -> None:
                    self.report_mistaken_block("Trang học tập", "Bị chặn nhầm khi làm bài")

                def on_privacy(icon: Any, item: Any) -> None:
                    self.open_privacy_portal()

                menu = pystray.Menu(
                    pystray.MenuItem(
                        lambda text: f"⏱️ Còn lại: {int(self.status.get('remaining_sec', 0) // 60)} phút",
                        None,
                        enabled=False,
                    ),
                    pystray.Menu.SEPARATOR,
                    pystray.MenuItem("Xin thêm giờ...", on_ask_time),
                    pystray.MenuItem("Báo chặn nhầm...", on_report_wrong),
                    pystray.MenuItem("Ứng dụng này ghi nhận gì về em...", on_privacy),
                )

                self._pystray_icon = pystray.Icon("OpenGuardKids", image, "OpenGuard Kids", menu)
                self._pystray_icon.run()
            except ImportError:
                logger.info("pystray không có sẵn trên hệ thống, chạy TrayUI ở chế độ headless.")

    def stop(self) -> None:
        """Dừng Tray UI."""
        self._running = False
        if self._pystray_icon:
            try:
                self._pystray_icon.stop()
            except Exception:
                pass
