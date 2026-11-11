import time


class Clock:
    """Đồng hồ đơn điệu + lệch so với server; phát hiện chỉnh đồng hồ hệ thống."""

    TOLERANCE_SEC = 5

    def __init__(self):
        self._mono0 = time.monotonic()
        self._wall0 = time.time()
        self.server_offset = 0.0

    def elapsed(self) -> float:
        return time.monotonic() - self._mono0

    def sync_server(self, server_ts: int) -> None:
        self.server_offset = server_ts - time.time()

    def tampered(self) -> bool:
        """True nếu đồng hồ treo tường lệch khỏi monotonic quá ngưỡng."""
        drift = (time.time() - self._wall0) - self.elapsed()
        return abs(drift) > self.TOLERANCE_SEC

    def trusted_now(self) -> float:
        return self._wall0 + self.elapsed() + self.server_offset
