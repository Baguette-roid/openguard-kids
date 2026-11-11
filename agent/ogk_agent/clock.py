"""Đồng hồ đáng tin cậy: kết hợp thời gian đơn điệu (monotonic) và server offset,
phát hiện hành vi can thiệp (chỉnh lùi/tiến đồng hồ hệ thống).
"""

from datetime import datetime
import time


class Clock:
    """Đồng hồ đơn điệu + lệch so với server; phát hiện chỉnh đồng hồ hệ thống."""

    TOLERANCE_SEC: float = 5.0

    def __init__(self, tolerance_sec: float = 5.0) -> None:
        self.TOLERANCE_SEC = tolerance_sec
        self._mono0: float = time.monotonic()
        self._wall0: float = time.time()
        self.server_offset: float = 0.0

    def elapsed(self) -> float:
        """Thời gian đơn điệu trôi qua kể từ khi khởi tạo (giây)."""
        return time.monotonic() - self._mono0

    def sync_server(self, server_ts: int | float) -> None:
        """Cập nhật offset so với mốc thời gian đáng tin cậy của máy chủ.

        Offset tính so với đồng hồ đơn điệu đáng tin cậy để không bị ảnh hưởng
        bởi việc thay đổi wall-clock cục bộ sau đó.
        """
        self.server_offset = float(server_ts) - (self._wall0 + self.elapsed())

    def tampered(self) -> bool:
        """True nếu đồng hồ treo tường lệch khỏi monotonic quá ngưỡng cho phép (mặc định 5s)."""
        drift = (time.time() - self._wall0) - self.elapsed()
        return abs(drift) > self.TOLERANCE_SEC

    def tamper_drift(self) -> float:
        """Tính độ lệch (giây) giữa đồng hồ treo tường và đồng hồ đơn điệu.

        Giá trị âm lớn biểu thị hành vi chỉnh lùi giờ hệ thống.
        """
        return (time.time() - self._wall0) - self.elapsed()

    def trusted_now(self) -> float:
        """Trả về thời gian đáng tin cậy (timestamp UNIX) dựa trên monotonic + server_offset."""
        return self._wall0 + self.elapsed() + self.server_offset

    def trusted_datetime(self) -> datetime:
        """Trả về đối tượng datetime cục bộ theo thời gian trusted_now()."""
        return datetime.fromtimestamp(self.trusted_now())

    def current_date_str(self) -> str:
        """Trả về chuỗi ngày YYYY-MM-DD theo trusted_now()."""
        return self.trusted_datetime().strftime("%Y-%m-%d")


def current_date_str(clock: Clock | None = None) -> str:
    """Trả về YYYY-MM-DD theo trusted_now() của clock (hoặc thời gian hiện tại nếu không truyền clock)."""
    if clock is not None:
        return clock.current_date_str()
    return datetime.now().strftime("%Y-%m-%d")
