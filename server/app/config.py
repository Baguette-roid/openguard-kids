import os
from datetime import timedelta, timezone

DB_URL = os.getenv("OGK_DB_URL", "sqlite:///./ogk.db")
DATA_KEY = os.getenv("OGK_DATA_KEY", "")  # 32 byte base64 cho AES-GCM, bắt buộc (xem README)
COOKIE_SECURE = os.getenv("OGK_COOKIE_SECURE", "1") != "0"  # chỉ tắt khi chạy thử qua http://localhost
SESSION_HOURS = 12
TZ = timezone(timedelta(hours=7))  # giờ Việt Nam, dùng để chia báo cáo theo ngày
