"""Dữ liệu mẫu để dựng giao diện trước khi có API.

shortcut: số liệu cứng, dùng chung cho mọi trẻ; thay bằng truy vấn thật khi xong S3 (policy), S6 (yêu cầu), S7 (reports/audit).
Chỉ dùng tên miền công khai, an toàn hoặc miền .example (quy định của đề).
"""
from shared.constants import ALWAYS_ALLOW_DOMAINS, SLOTS_PER_DAY

CHILDREN = [
    dict(id=1, name="Na", birth_year=2016, quota_min=90, used_min=62, locked=False),
    dict(id=2, name="Bin", birth_year=2018, quota_min=60, used_min=60, locked=True),
]


def child(cid: str | None) -> dict:
    return next((c for c in CHILDREN if str(c["id"]) == cid), CHILDREN[0])


DAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]
DAYS_SHORT = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]

# 7 ngày gần nhất: (nhãn, phút đã dùng, hạn mức)
WEEK = [("T5", 70, 90), ("T6", 88, 90), ("T7", 118, 120), ("CN", 95, 120),
        ("T2", 85, 90), ("T3", 90, 90), ("Hôm nay", 62, 90)]

# (tên, nhóm, phút)
APPS_TODAY = [("scratch.exe", "education", 25), ("chrome.exe", "uncategorized", 18),
              ("winword.exe", "education", 9), ("mspaint.exe", "entertainment", 6),
              ("minecraft.exe", "games", 4)]
APPS_WEEK = [("chrome.exe", "uncategorized", 171), ("scratch.exe", "education", 148),
             ("minecraft.exe", "games", 96), ("winword.exe", "education", 61),
             ("zoom.exe", "education", 45), ("mspaint.exe", "entertainment", 33),
             ("powerpnt.exe", "education", 21), ("vlc.exe", "entertainment", 16),
             ("calc.exe", "education", 9), ("notepad.exe", "uncategorized", 8)]
DOMAINS_TODAY = [("khanacademy.org", "education", 14), ("wikipedia.org", "education", 7),
                 ("youtube.com", "entertainment", 5), ("olm.vn", "education", 4)]
DOMAINS_WEEK = [("khanacademy.org", "education", 88), ("youtube.com", "entertainment", 64),
                ("olm.vn", "education", 52), ("wikipedia.org", "education", 41),
                ("mit.edu", "education", 37), ("google.com", "uncategorized", 30),
                ("violympic.vn", "education", 22), ("vnexpress.net", "uncategorized", 12),
                ("hocmai.vn", "education", 9), ("example.org", "uncategorized", 3)]

# (thứ bị chặn, lý do, ai đặt luật, lúc)
BLOCKS_TODAY = [
    ("mangxahoi.example", "Trang này thuộc nhóm Mạng xã hội, nhóm đang tạm chặn cho các bạn 6–11 tuổi.", "Mẹ", "16:42"),
    ("game.exe", "Ứng dụng này nằm trong danh sách chưa được mở.", "Bố", "17:05"),
]
BLOCKED_WEEK = 9

REQUESTS_PENDING = [
    dict(id=12, child="Na", kind="Xin thêm giờ", subject="", note="Con đang làm dở bài Scratch.", at="Hôm nay 17:48"),
    dict(id=11, child="Na", kind="Bị chặn nhầm", subject="trochoi.example", note="Cô giao bài trên trang này.", at="Hôm nay 16:45"),
]
REQUESTS_DONE = [
    dict(child="Na", kind="Xin thêm giờ", subject="", at="Hôm qua 19:10", result="Đồng ý",
         reply="Mẹ cho thêm 15 phút, nhớ cho mắt nghỉ nhé."),
    dict(child="Bin", kind="Bị chặn nhầm", subject="mangxahoi.example", at="Thứ Hai 18:02", result="Từ chối",
         reply="Trang này dành cho các anh chị lớn hơn, bố sẽ giải thích thêm tối nay."),
]

# (lúc, ai, IP, thay đổi gì, giá trị cũ, giá trị mới, lời cho trẻ)
AUDIT = [
    ("Hôm nay 07:15", "Mẹ", "192.168.1.20", "Hạn mức ngày thường", "60 phút", "90 phút",
     "Mẹ tăng giờ dùng máy ngày đi học từ 60 lên 90 phút."),
    ("Hôm qua 21:30", "Bố", "192.168.1.31", "Danh sách ứng dụng chặn", "(trống)", "game.exe",
     "Bố thêm game.exe vào danh sách chưa được mở."),
    ("Chủ nhật 09:02", "Mẹ", "192.168.1.20", "Lịch Thứ Bảy", "08:00–11:00", "08:00–11:00, 15:00–20:00",
     "Mẹ mở thêm giờ buổi chiều Thứ Bảy."),
    ("Thứ Sáu 20:11", "Mẹ", "192.168.1.20", "Lệnh khẩn", "", "Thêm 15 phút",
     "Mẹ cho em thêm 15 phút."),
]

CATEGORIES = [("education", "Học tập"), ("entertainment", "Giải trí"), ("social", "Mạng xã hội"),
              ("games", "Trò chơi"), ("inappropriate", "Không phù hợp lứa tuổi"),
              ("uncategorized", "Chưa phân loại")]
CATEGORY_NAMES = dict(CATEGORIES)


def _schedule() -> list[list[bool]]:
    def day(*ranges):  # ranges theo giờ, vd (17, 20)
        return [any(a * 2 <= s < b * 2 for a, b in ranges) for s in range(SLOTS_PER_DAY)]
    return [day((17, 20))] * 5 + [day((8, 11), (15, 20))] * 2


POLICY = dict(
    version=7, quota_weekday_min=90, quota_weekend_min=120, schedule=_schedule(), safesearch=True,
    category_actions=dict(education="allow", entertainment="allow", social="block",
                          games="allow", inappropriate="block", uncategorized="allow"),
    app_rules=[dict(name="game.exe", sha256="9f2c4e1ab07d", by="Bố")],
    blocked_domains=["mangxahoi.example"], allowed_domains=["trochoi.example"],
    always_allow=list(ALWAYS_ALLOW_DOMAINS),
)

DEVICES = [
    dict(hostname="NA-LAPTOP", child="Na", online=True, last_seen="1 phút trước", policy_version=7),
    dict(hostname="PC-PHONGKHACH", child="Bin", online=False, last_seen="3 ngày trước", policy_version=5),
]
PAIRING = dict(code="K7M2PX9D", ttl_sec=600)
