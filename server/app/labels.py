"""Nhãn tiếng Việt dùng chung cho giao diện và nhật ký kiểm toán."""
from shared.constants import DAY_HOURS

DAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]
DAYS_SHORT = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]

CATEGORIES = [("education", "Học tập"), ("entertainment", "Giải trí"), ("social", "Mạng xã hội"),
              ("games", "Trò chơi"), ("inappropriate", "Không phù hợp lứa tuổi"),
              ("uncategorized", "Chưa phân loại")]
CATEGORY_NAMES = dict(CATEGORIES)
ACTION_NAMES = {"allow": "Cho phép", "block": "Chặn"}
KIND_NAMES = {"more_time": "Xin thêm giờ", "unblock": "Bị chặn nhầm"}
STATUS_NAMES = {"pending": "Đang chờ", "granted": "Đồng ý", "denied": "Từ chối"}
COMMAND_NAMES = {"lock": "Khóa máy ngay", "unlock": "Mở khóa", "add_time": "Thêm 15 phút",
                 "wipe": "Xóa bộ nhớ trên máy của con"}

APP_NAMES = {"winword": "Word", "excel": "Excel", "powerpnt": "PowerPoint", "mspaint": "Paint",
             "msedge": "Edge", "explorer": "Thư mục", "notepad": "Notepad"}


APP_ICONS = {"scratch": "code", "winword": "doc", "excel": "doc", "powerpnt": "doc", "notepad": "doc", "mspaint": "paint",
             "minecraft": "games", "roblox": "games", "chrome": "web", "msedge": "web", "firefox": "web"}


def app_icon(exe: str) -> str:
    return APP_ICONS.get(exe.lower().removesuffix(".exe"), "app")


def sky_phase(hour: int) -> str:
    """Bầu trời theo giờ Việt Nam: bình minh, ban ngày, hoàng hôn, đêm."""
    if hour not in DAY_HOURS:
        return "night"
    return "dawn" if hour < 9 else "day" if hour < 16 else "dusk"


def app_name(exe: str) -> str:
    """scratch.exe -> Scratch, winword.exe -> Word (màn hình của trẻ không hiện đuôi .exe)."""
    stem = exe.removesuffix(".exe").removesuffix(".EXE")
    return APP_NAMES.get(stem.lower(), stem[:1].upper() + stem[1:])


def slot_ranges(day: list[bool]) -> str:
    """[False, True, True, ...] -> "00:30–01:30, ..." (mỗi ô 30 phút)."""
    out, start = [], None
    for i, on in enumerate([*day, False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            out.append(f"{start // 2:02d}:{start % 2 * 30:02d}–{i // 2:02d}:{i % 2 * 30:02d}")
            start = None
    return ", ".join(out) or "khóa cả ngày"
