"""Bộ đếm thời gian sử dụng màn hình (ScreenTimeCounter):
- Cộng dồn thời gian dùng thực tế, bỏ qua khi khóa màn hình hoặc rảnh > 5 phút.
- Quản lý hạn mức ngày thường / cuối tuần, ngân sách từng nhóm ứng dụng.
- Cảnh báo các mốc 10 phút, 5 phút, 1 phút (WARN_MINUTES).
- Quản lý ân hạn 60 giây (GRACE_SEC) trước khi kích hoạt khóa màn hình.
- Xử lý cấp thêm giờ (add_time) và sang ngày mới (day rollover).
"""

from datetime import datetime

from shared.constants import GRACE_SEC, IDLE_LIMIT_SEC, WARN_MINUTES
from shared.schemas import Policy


class ScreenTimeCounter:
    """Cộng dồn thời gian dùng thực; không tính khi khóa máy hoặc rảnh > 5 phút."""

    def __init__(
        self,
        used_sec: float = 0.0,
        group_used_sec: dict[str, float] | None = None,
        current_day: str | None = None,
    ) -> None:
        self.used_sec: float = float(used_sec)
        self.group_used_sec: dict[str, float] = dict(group_used_sec) if group_used_sec else {}
        self.current_day: str | None = current_day

        # Cấp thêm giờ tạm thời trong ngày
        self.extra_quota_sec: float = 0.0

        # Trạng thái cảnh báo đã phát (10, 5, 1 phút)
        self.warned_levels: set[int] = set()

        # Quản lý ân hạn (grace period)
        self.in_grace: bool = False
        self.grace_remaining_sec: float = float(GRACE_SEC)
        self.should_lock: bool = False

    def tick(
        self,
        dt: float,
        locked: bool,
        idle_sec: float,
        active_groups: list[str] | None = None,
    ) -> None:
        """Cộng dồn thời gian dùng thực tế mỗi chu kỳ dt giây.

        - Bỏ qua nếu máy đang khóa (locked) hoặc không có tương tác người dùng (idle_sec >= IDLE_LIMIT_SEC).
        - Đếm ngược thời gian ân hạn nếu đang trong grace period.
        """
        # Nếu đang khóa, không đếm
        if locked:
            return

        # Nếu rảnh (idle), không đếm
        if idle_sec >= IDLE_LIMIT_SEC:
            return

        # Đang trong ân hạn: đếm ngược ân hạn
        if self.in_grace:
            self.grace_remaining_sec = max(0.0, self.grace_remaining_sec - dt)
            if self.grace_remaining_sec <= 0:
                self.in_grace = False
                self.should_lock = True
            return

        # Cộng dồn thời gian sử dụng
        self.used_sec += dt

        if active_groups:
            for g in active_groups:
                self.group_used_sec[g] = self.group_used_sec.get(g, 0.0) + dt

    @staticmethod
    def get_daily_quota(policy: Policy, now_dt: datetime) -> int:
        """Trả về hạn mức phút cho ngày hiện tại (Thứ 2-6: weekday, Thứ 7-CN: weekend)."""
        # weekday(): Thứ 2 là 0, ..., Chủ Nhật là 6
        if now_dt.weekday() < 5:
            return policy.quota_weekday_min
        return policy.quota_weekend_min

    def remaining(self, quota_min: int) -> float:
        """Trả về số giây còn lại của hạn mức trong ngày (>= 0). Đã bao gồm extra_quota_sec."""
        total_quota_sec = quota_min * 60 + self.extra_quota_sec
        return max(0.0, total_quota_sec - self.used_sec)

    def group_remaining(self, group: str, budget_min: int) -> float:
        """Trả về số giây còn lại cho một nhóm ứng dụng cụ thể (>= 0)."""
        used = self.group_used_sec.get(group, 0.0)
        return max(0.0, budget_min * 60 - used)

    def check_warning(self, remaining_sec: float) -> int | None:
        """Kiểm tra xem đã chạm mốc cảnh báo (10, 5, 1 phút) chưa.

        Trả về số phút (10, 5 hoặc 1) nếu chạm mốc và chưa được cảnh báo trước đó,
        hoặc None nếu không có cảnh báo mới.
        """
        for m in sorted(WARN_MINUTES, reverse=True):
            if remaining_sec <= m * 60 and m not in self.warned_levels:
                self.warned_levels.add(m)
                return m
        return None

    def update_grace_state(self, remaining_sec: float) -> tuple[bool, bool]:
        """Cập nhật trạng thái ân hạn khi hết giờ.

        Trả về (in_grace, should_lock).
        """
        if remaining_sec <= 0:
            if not self.in_grace and not self.should_lock:
                self.in_grace = True
                self.grace_remaining_sec = float(GRACE_SEC)
        else:
            # Còn giờ: reset grace
            if self.in_grace or self.should_lock:
                self.in_grace = False
                self.should_lock = False
                self.grace_remaining_sec = float(GRACE_SEC)

        return self.in_grace, self.should_lock

    def add_time(self, minutes: int, current_quota_min: int | None = None) -> None:
        """Cấp thêm thời gian sử dụng (phút). Reset trạng thái khóa và ân hạn nếu hợp lệ."""
        if minutes <= 0:
            return

        self.extra_quota_sec += minutes * 60

        # Tắt trạng thái khóa và ân hạn
        self.should_lock = False
        self.in_grace = False
        self.grace_remaining_sec = float(GRACE_SEC)

        # Reset các mốc cảnh báo đã phát nếu thời gian còn lại đã cao hơn mốc đó
        if current_quota_min is not None:
            rem = self.remaining(current_quota_min)
            for m in list(self.warned_levels):
                if rem > m * 60:
                    self.warned_levels.remove(m)
        else:
            # Nếu không truyền quota, reset các cảnh báo 5m, 1m nếu thêm >= 10m
            if minutes >= 10:
                self.warned_levels.clear()
            elif minutes >= 5:
                self.warned_levels.discard(5)
                self.warned_levels.discard(1)
            elif minutes >= 1:
                self.warned_levels.discard(1)

    def check_day_rollover(self, today_str: str) -> bool:
        """Kiểm tra và thực hiện rollover khi sang ngày mới:

        Reset `used_sec`, `group_used_sec`, `warned_levels`, `extra_quota_sec`,
        tắt trạng thái khóa và ân hạn.
        """
        if self.current_day is None:
            self.current_day = today_str
            return False

        if today_str != self.current_day:
            self.used_sec = 0.0
            self.group_used_sec.clear()
            self.warned_levels.clear()
            self.extra_quota_sec = 0.0
            self.in_grace = False
            self.grace_remaining_sec = float(GRACE_SEC)
            self.should_lock = False
            self.current_day = today_str
            return True

        return False


# Alias phục vụ các cách gọi tên lớp
ScreenTimeTracker = ScreenTimeCounter
