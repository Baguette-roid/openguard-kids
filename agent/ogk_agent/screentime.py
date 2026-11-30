from shared.constants import IDLE_LIMIT_SEC


class ScreenTimeCounter:
    """Cộng dồn thời gian dùng thực bằng dt đơn điệu; không tính khi khóa máy hoặc rảnh > 5 phút."""

    def __init__(self, used_sec: float = 0.0):
        self.used_sec = used_sec

    def tick(self, dt: float, locked: bool, idle_sec: float) -> None:
        if locked or idle_sec >= IDLE_LIMIT_SEC or dt <= 0:
            return
        self.used_sec += dt

    def remaining(self, quota_min: int) -> float:
        return max(0.0, quota_min * 60 - self.used_sec)
