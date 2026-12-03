import time


class Clock:
    """Đồng hồ đơn điệu + lệch so với server; phát hiện chỉnh đồng hồ hệ thống."""

    TOLERANCE_SEC = 5
    SERVER_TOLERANCE_SEC = 120  # chừa trễ mạng giữa hai heartbeat

    def __init__(self, wall=time.time, mono=time.monotonic):
        self._wall, self._mono = wall, mono
        self._mono0 = mono()
        self._wall0 = wall()
        self._anchor_mono = self._mono0
        self._anchor_wall = self._wall0
        self.server_offset = 0.0

    def elapsed(self) -> float:
        return self._mono() - self._mono0

    def sync_server(self, server_ts: int) -> None:
        self.server_offset = server_ts - (self._wall0 + self.elapsed())

    def check_server(self, server_ts: int) -> bool:
        """Gọi mỗi heartbeat: True nếu đồng hồ máy lệch quá ngưỡng so với server."""
        self.sync_server(server_ts)
        return abs(server_ts - self._wall()) > self.SERVER_TOLERANCE_SEC

    def tampered(self) -> bool:
        """True (một lần cho mỗi lần chỉnh) nếu đồng hồ treo tường lệch khỏi monotonic quá ngưỡng."""
        drift = (self._wall() - self._anchor_wall) - (self._mono() - self._anchor_mono)
        if abs(drift) <= self.TOLERANCE_SEC:
            return False
        # Chỉ neo lại mốc phát hiện chỉnh tiếp theo; KHÔNG thay _wall0/_mono0 để trusted_now() không bị lệch theo.
        self._anchor_mono, self._anchor_wall = self._mono(), self._wall()
        return True

    def trusted_now(self) -> float:
        return self._wall0 + self.elapsed() + self.server_offset
