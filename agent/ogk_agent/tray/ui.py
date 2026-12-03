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
import queue
import sys
import webbrowser
from functools import partial

from ogk_agent import localapi
from ogk_agent.config import LOCAL_API_PORT, LOCAL_TOKEN_FILE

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


def idle_sec() -> float:
    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_uint)]
    lii = LASTINPUTINFO(ctypes.sizeof(LASTINPUTINFO), 0)
    ctypes.windll.user32.GetLastInputInfo(ctypes.byref(lii))
    return (ctypes.windll.kernel32.GetTickCount() - lii.dwTime) / 1000


def fg_pid() -> int:
    """pid của cửa sổ trước; service ở session 0 không tự đọc được (A5)."""
    pid = ctypes.c_ulong(0)
    ctypes.windll.user32.GetWindowThreadProcessId(ctypes.windll.user32.GetForegroundWindow(), ctypes.byref(pid))
    return pid.value


def session_locked() -> bool:
    """Màn hình khóa đang hiện thì không chuyển được sang desktop nhập liệu."""
    u = ctypes.windll.user32
    h = u.OpenInputDesktop(0, False, 0x0100)  # DESKTOP_SWITCHDESKTOP
    if not h:
        return True
    ok = u.SwitchDesktop(h)
    u.CloseDesktop(h)
    return not ok


def draw_icon():
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((2, 2, 62, 62), fill=(91, 58, 160), outline=(255, 255, 255), width=3)
    d.line((32, 32, 32, 14), fill="white", width=5)
    d.line((32, 32, 46, 38), fill="white", width=5)
    return img


def main() -> int:
    import tkinter as tk
    from tkinter import messagebox, simpledialog

    import pystray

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
    st = {"remaining": None, "lock_pending": False}
    item = pystray.MenuItem
    icon = pystray.Icon("ogk", draw_icon(), "OpenGuard Kids", pystray.Menu(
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
    icon.notify("OpenGuard Kids đang bật. Bấm vào biểu tượng đồng hồ để xem còn bao nhiêu giờ.", "OpenGuard Kids")

    def show_reason(title: str, text: str) -> None:
        w = tk.Toplevel(root)
        w.title(title)
        w.attributes("-topmost", True)
        tk.Label(w, text=text, font=("Segoe UI", 16), wraplength=520, justify="left", padx=24, pady=24).pack()
        tk.Button(w, text="Em đã hiểu", font=("Segoe UI", 14), command=w.destroy).pack(pady=(0, 20))
        w.after(LOCK_DELAY_MS + 2000, w.destroy)

    def lock_now() -> None:
        st["lock_pending"] = False
        ctypes.windll.user32.LockWorkStation()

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
