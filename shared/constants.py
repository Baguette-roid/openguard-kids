HEARTBEAT_SEC = 60
IDLE_LIMIT_SEC = 300
GRACE_SEC = 60
WARN_MINUTES = (10, 5, 1)
PAIRING_CODE_LEN = 8
PAIRING_TTL_SEC = 600
ACCESS_TOKEN_TTL_SEC = 900
RETENTION_DAYS = 90
SLOTS_PER_DAY = 48
DAY_HOURS = range(5, 18)  # giờ hiện mặt trời; ngoài khoảng này là mặt trăng

# NT6: không bao giờ chặn
ALWAYS_ALLOW_DOMAINS = (
    "111.vn",
    "tongdai111.vn",  # Tổng đài quốc gia bảo vệ trẻ em 111
    "edu.vn",  # mọi cổng trường (vd hcm.edu.vn, hanoi.edu.vn); nhóm đã chốt giữ rộng 2026-11-25
    "moet.gov.vn",  # Bộ Giáo dục và Đào tạo
    "vnedu.vn",  # sổ liên lạc điện tử của trường
)
