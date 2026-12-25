"""Bộ não thời gian: quota ngày, lịch 7×48, cảnh báo, ân hạn, lệnh của phụ huynh, ngân sách nhóm.

Chỉ đếm bằng `dt` đơn điệu do service truyền vào, nên chỉnh đồng hồ treo tường không cộng thêm giờ.
"""
from dataclasses import dataclass, field
from datetime import date, datetime

from ogk_agent.schedule import allowed_now
from ogk_agent.screentime import ScreenTimeCounter
from shared.constants import GRACE_SEC, WARN_MINUTES
from shared.schemas import EventType, Policy

SUBJECT = "screen_time"


@dataclass
class Decision:
    lock: bool
    reason: str
    remaining_sec: float
    events: list[tuple[EventType, str, int]] = field(default_factory=list)
    blocked_groups: list[str] = field(default_factory=list)  # nhóm app hết ngân sách (chặn app, không khóa máy)


class Limits:
    def __init__(self, used_sec: float = 0.0, day: date | None = None):
        self.counter = ScreenTimeCounter(used_sec)
        self.day = day
        self.group_used: dict[str, float] = {}
        self.bonus_sec = 0.0
        # shortcut: không lưu xuống đĩa, khởi động lại máy là mất phần còn lại; lưu hạn chót nếu người dùng phàn nàn
        self.open_sec = 0.0  # còn được mở ngoài lịch bao lâu, đếm từ lúc phụ huynh cho thêm giờ
        self.forced: bool | None = None  # True: phụ huynh khóa; False: phụ huynh mở khóa đến hết ngày
        self._warned: set[int] = set()
        self._grace_left: float | None = None
        self._locked = False
        self._group_blocked: set[str] = set()

    def add_time(self, minutes: int) -> None:
        self.bonus_sec += minutes * 60
        self.open_sec += minutes * 60
        self._grace_left = None

    def force_lock(self) -> None:
        self.forced = True

    def force_unlock(self) -> None:
        self.forced = False

    def reset_day(self) -> None:
        self.counter.used_sec = 0.0
        self.group_used.clear()
        self.bonus_sec = 0.0
        self.forced = None
        self._warned.clear()
        self._grace_left = None
        self._group_blocked.clear()

    def tick(self, now_wall: datetime, dt: float, locked_session: bool, idle_sec: float,
             policy: Policy, foreground_group: str | None = None) -> Decision:
        today = now_wall.date()
        if self.day is None:
            self.day = today
        elif today > self.day:  # chỉ sang ngày khi tiến; lùi đồng hồ không reset quota
            self.day = today
            self.reset_day()

        events: list[tuple[EventType, str, int]] = []
        self.counter.tick(dt, locked_session, idle_sec)
        if foreground_group in policy.group_budgets_min:
            g = ScreenTimeCounter(self.group_used.get(foreground_group, 0.0))
            g.tick(dt, locked_session, idle_sec)
            self.group_used[foreground_group] = g.used_sec
        for grp, budget in policy.group_budgets_min.items():
            if grp not in self._group_blocked and self.group_used.get(grp, 0.0) >= budget * 60:
                self._group_blocked.add(grp)
                events.append((EventType.locked, grp, int(self.group_used[grp])))

        quota_min = policy.quota_weekend_min if self.day.weekday() >= 5 else policy.quota_weekday_min
        remaining = quota_min * 60 + self.bonus_sec - self.counter.used_sec
        self.open_sec = max(0.0, self.open_sec - max(dt, 0.0))
        in_schedule = allowed_now(policy.schedule, now_wall)
        if self.forced is None and not in_schedule and self.open_sec:
            remaining = min(remaining, self.open_sec)  # để nhắc 10/5/1 phút theo giờ mở thêm
        self._warned = {m for m in self._warned if remaining <= m * 60}  # add_time thì bật lại mốc
        for m in WARN_MINUTES:
            if 0 < remaining <= m * 60 and m not in self._warned:
                self._warned.add(m)
                events.append((EventType.quota_warning, SUBJECT, int(remaining)))

        lock, reason = False, ""
        if self.forced is True:
            lock, reason = True, "Bố mẹ đã khóa máy."
        elif self.forced is False:
            pass
        elif not in_schedule and not self.open_sec:
            lock, reason = True, "Bây giờ chưa phải giờ dùng máy."
        elif remaining <= 0:
            if self._grace_left is None:
                self._grace_left = float(GRACE_SEC)
            else:
                self._grace_left -= max(dt, 0.0)
            if self._grace_left <= 0:
                lock, reason = True, "Hôm nay con đã dùng hết giờ chơi máy."
        else:
            self._grace_left = None

        if lock and not self._locked:
            events.append((EventType.locked, SUBJECT, int(self.counter.used_sec)))
        self._locked = lock
        if lock and policy.rule_author:
            reason += f" Luật do {policy.rule_author} đặt."
        return Decision(lock, reason, max(0.0, remaining), events, sorted(self._group_blocked))
