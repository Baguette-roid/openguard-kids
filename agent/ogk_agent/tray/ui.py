"""Tray chạy trong phiên của trẻ: python -m ogk_agent tray (install.ps1 đặt chạy khi đăng nhập).

- Biểu tượng khay luôn hiện, tooltip + dòng đầu menu là thời gian còn lại, thông báo khi khởi động.
- "Xin thêm giờ", "Em nghĩ trang này bị chặn nhầm" -> localapi -> service -> POST /requests.
- "Ứng dụng này ghi nhận gì về em" -> mở /auth/child-link trong trình duyệt.
- Cửa sổ lý do khi app bị chặn hoặc khi khóa máy (lý do + ai đặt luật), rồi khóa phiên bằng LockWorkStation
  (service ở session 0 không khóa được).
- NT1: tạo biểu tượng lỗi hoặc biểu tượng không hiện (icon.visible False) -> gửi /stop tới service, service
  ghi sự kiện `tray_missing` rồi tự dừng; tray thoát.
"""
import ctypes
import math
import os
import plistlib
import queue
import re
import subprocess
import sys
import webbrowser
from datetime import datetime
from functools import partial

from ogk_agent import localapi
from ogk_agent.config import LOCAL_API_PORT, LOCAL_TOKEN_FILE
from shared.constants import DAY_HOURS

WARN_AT = (10, 5, 1)
LOCK_DELAY_MS = 8000  # cho trẻ đọc lý do trước khi khóa


def fmt_remaining(sec: int | None) -> str:
    if sec is None:
        return "Chưa kết nối dịch vụ"
    h, m = divmod(max(0, int(sec)) // 60, 60)
    return f"Còn {h} giờ {m:02d} phút" if h else f"Còn {m} phút"


def warn_due(prev: int | None, cur: int) -> int | None:
    """Mốc cảnh báo (phút) vừa vượt qua giữa hai lần hỏi, hoặc None."""
    if prev is None:
        return None
    return next((m for m in WARN_AT if cur <= m * 60 < prev and cur > 0), None)


def _mac_cmd(args: list[str], timeout: float = 2.0) -> bytes:
    try:
        return subprocess.check_output(args, timeout=timeout, stderr=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return b""


def idle_sec() -> float:
    if sys.platform == "darwin":
        out = _mac_cmd(["ioreg", "-c", "IOHIDSystem"]).decode("utf-8", "ignore")
        m = re.search(r'"HIDIdleTime"\s*=\s*(\d+)', out)
        return int(m.group(1)) / 1e9 if m else 0.0
    if os.name != "nt":
        return 0.0
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    lii = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii))
    return (ctypes.windll.kernel32.GetTickCount() - lii.dwTime) / 1000


def fg_pid() -> int:
    """pid của cửa sổ trước; service ở session 0 không tự đọc được."""
    if sys.platform == "darwin":
        out = _mac_cmd(["osascript", "-e", 'tell application "System Events" to get unix id of first application process whose frontmost is true'])
        try:
            return int(out.strip())
        except ValueError:
            return 0
    if os.name != "nt":
        return 0
    pid = ctypes.c_ulong(0)
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.windll.user32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value


def session_locked() -> bool:
    """Màn hình khóa đang hiện thì không chuyển được sang desktop nhập liệu."""
    if sys.platform == "darwin":
        raw = _mac_cmd(["ioreg", "-n", "Root", "-d1", "-a"])
        try:
            data = plistlib.loads(raw) if raw else {}
            return any(u.get("CGSSessionScreenIsLocked") for u in data.get("IOConsoleUsers", ()))
        except Exception:
            return False
    if os.name != "nt":
        return False
    u = ctypes.windll.user32
    h = u.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
    if not h:
        return True
    ok = u.SwitchDesktop(h)
    u.CloseDesktop(h)
    return not ok


def is_night() -> bool:
    return datetime.now().hour not in DAY_HOURS


def draw_icon(night: bool):
    """Mặt trời ban ngày, mặt trăng buổi tối, giống đồng hồ bầu trời trên trang web."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (256, 256), (0, 0, 0, 0))  # vẽ to rồi thu nhỏ cho mịn cạnh
    d = ImageDraw.Draw(img)
    if night:
        d.ellipse((4, 4, 252, 252), fill=(27, 33, 80), outline=(255, 255, 255), width=8)
        d.ellipse((56, 52, 204, 200), fill=(255, 240, 184))
        d.ellipse((104, 32, 236, 164), fill=(27, 33, 80))
    else:
        d.ellipse((4, 4, 252, 252), fill=(109, 187, 240), outline=(255, 255, 255), width=8)
        for i in range(8):
            a = math.radians(i * 45)
            d.line([(128 + r * math.cos(a), 128 + r * math.sin(a)) for r in (74, 100)], fill=(255, 194, 61), width=16)
        d.ellipse((72, 72, 184, 184), fill=(255, 194, 61))
    return img.resize((64, 64), Image.LANCZOS)


def main() -> int:
    import tkinter as tk
    from tkinter import messagebox, simpledialog

    import pystray
    from PIL import ImageTk

    root = tk.Tk()
    root.withdraw()
    try:
        token_box = {"token": LOCAL_TOKEN_FILE.read_text(encoding="utf-8").strip()}
    except OSError:
        messagebox.showerror("OpenGuard Kids", "Dịch vụ OpenGuard Kids chưa chạy.")
        return 1

    def api(path: str, body: dict | None = None, *, timeout: float = 20) -> dict:
        try:
            return localapi.call(path, body, token=token_box["token"], port=LOCAL_API_PORT, timeout=timeout)
        except RuntimeError as e:
            if "sai token" in str(e).lower():
                token_box["token"] = LOCAL_TOKEN_FILE.read_text(encoding="utf-8").strip()
                return localapi.call(path, body, token=token_box["token"], port=LOCAL_API_PORT, timeout=timeout)
            raise

    actions: queue.SimpleQueue = queue.SimpleQueue()  # menu chạy ở luồng của pystray; tkinter chỉ ở luồng chính
    st = {"remaining": None, "lock_pending": False, "night": is_night()}
    item = pystray.MenuItem
    icon = pystray.Icon("ogk", draw_icon(st["night"]), "OpenGuard Kids", pystray.Menu(
        item(lambda _i: fmt_remaining(st["remaining"]), None, enabled=False),
        item("Xin thêm giờ", lambda: actions.put("more_time")),
        item("Em nghĩ trang này bị chặn nhầm", lambda: actions.put("unblock")),
        item("Ứng dụng này ghi nhận gì về em", lambda: actions.put("privacy"))))
    try:
        icon.run_detached()
        icon.visible = True
        shown = icon.visible
    except Exception:
        shown = False
    if not shown:  # NT1: không hiện được biểu tượng -> báo service ghi nhận tray_missing và tự dừng
        try:
            api("/stop", {})
        except Exception:
            pass
        return 1
    icon.notify("OpenGuard Kids đang bật. Bấm vào biểu tượng mặt trời hoặc mặt trăng để xem còn bao nhiêu giờ.", "OpenGuard Kids")

    def show_reason(title: str, text: str) -> None:
        w = tk.Toplevel(root)
        w.title(title)
        w.attributes("-topmost", True)
        w.configure(bg="white")
        w.image = ImageTk.PhotoImage(draw_icon(st["night"]))  # giữ tham chiếu, nếu không tkinter xóa ảnh
        tk.Label(w, image=w.image, text=text, compound="left", font=("Segoe UI", 13), wraplength=460, justify="left",
                 bg="white", fg="#1B2150", padx=24, pady=24).pack()
        tk.Button(w, text="Em đã hiểu", font=("Segoe UI", 12), bg="#2B3585", fg="white", relief="flat", padx=16, pady=6,
                  command=w.destroy).pack(pady=(0, 20))
        w.after(LOCK_DELAY_MS + 2000, w.destroy)

    def lock_now() -> None:
        st["lock_pending"] = False
        if os.name == "nt":
            ctypes.windll.user32.LockWorkStation()
        elif sys.platform == "darwin":
            cgs = "/System/Library/CoreServices/Menu Extras/User.menu/Contents/Resources/CGSession"
            cmd = [cgs, "-suspend"] if os.path.exists(cgs) else ["pmset", "displaysleepnow"]
            subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def do(action: str) -> None:
        try:
            if action == "more_time":
                note = simpledialog.askstring("Xin thêm giờ", "Em cần thêm giờ để làm gì? (có thể bỏ trống)",
                                              parent=root) or ""
                api("/request", {"kind": "more_time", "note": note[:200]})
                messagebox.showinfo("Đã gửi", "Đã gửi cho bố mẹ. Em chờ bố mẹ trả lời nhé.")
            elif action == "unblock":
                site = simpledialog.askstring("Em nghĩ trang này bị chặn nhầm",
                                              "Tên trang bị chặn (ví dụ: vnexpress.net):", parent=root)
                if site:
                    api("/request", {"kind": "unblock", "subject": site.strip()})
                    messagebox.showinfo("Đã gửi", "Đã gửi cho bố mẹ xem lại.")
            elif action == "privacy":
                url = api("/child-link")["url"]
                if url.startswith(("https://", "http://")):
                    webbrowser.open(url)
        except Exception as e:
            messagebox.showerror("Chưa gửi được", f"Chưa gửi được, em thử lại sau nhé.\n({e})")

    def poll() -> None:
        try:
            s = api("/tray", {"idle_sec": idle_sec(), "session_locked": session_locked(), "fg_pid": fg_pid()}, timeout=3)
        except Exception:
            s = None
        if s:
            rem = s["remaining_sec"]
            if (m := warn_due(st["remaining"], rem)) and not s["fail_open"]:
                icon.notify(f"Còn {m} phút nữa là hết giờ dùng máy hôm nay.", "OpenGuard Kids")
            st["remaining"] = rem
            for b in s["blocked"]:
                show_reason("Ứng dụng bị chặn", b["reason"])
            if s["lock"] and not st["lock_pending"] and not session_locked():
                st["lock_pending"] = True
                show_reason("Máy sắp khóa", s["reason"] or "Bố mẹ đã khóa máy.")
                root.after(LOCK_DELAY_MS, lock_now)
        else:
            st["remaining"] = None
        if st["night"] != is_night():
            st["night"] = not st["night"]
            icon.icon = draw_icon(st["night"])
        icon.title = ("OpenGuard Kids - " + fmt_remaining(st["remaining"]))[:127]
        icon.update_menu()
        while not actions.empty():
            do(actions.get())
        root.after(1000, poll)

    root.after(0, poll)
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
