from datetime import datetime, timedelta

from ogk_agent.clock import Clock
from ogk_agent.limits import Limits
from shared.schemas import EventType, Policy

MON = datetime(2026, 11, 9, 9, 0)  # Thứ Hai
SAT = datetime(2026, 11, 14, 9, 0)


def pol(**kw):
    kw.setdefault("schedule", [[True] * 48 for _ in range(7)])
    return Policy(version=1, child_id="c1", **kw)


def run(lim, p, start, seconds, step=5, **kw):
    """Chạy tick giả lập; trả về (giây lúc khóa đầu tiên | None, quyết định cuối, mọi sự kiện)."""
    first_lock, events, d = None, [], None
    for i in range(1, seconds // step + 1):
        d = lim.tick(start + timedelta(seconds=i * step), step, kw.get("locked", False),
                     kw.get("idle", 0), p, kw.get("group"))
        events += d.events
        if d.lock and first_lock is None:
            first_lock = i * step
    return first_lock, d, events


def test_quota_3min_locks_after_grace():
    first, d, ev = run(Limits(), pol(quota_weekday_min=3), MON, 600)
    assert first == 180 + 60  # hết quota ở giây 180, ân hạn đúng 60s
    assert "hết giờ" in d.reason
    assert [e for e in ev if e[0] == EventType.locked] == [(EventType.locked, "screen_time", 240)]


def test_outside_schedule_locks_next_tick():
    p = pol(quota_weekday_min=600)
    p.schedule[0][19] = False  # Thứ Hai 09:30–10:00
    lim = Limits()
    assert not lim.tick(datetime(2026, 11, 9, 9, 29, 58), 5, False, 0, p).lock
    assert lim.tick(datetime(2026, 11, 9, 9, 30, 3), 5, False, 0, p).lock


def test_warnings_once_each():
    _, _, ev = run(Limits(), pol(quota_weekday_min=15), MON, 20 * 60)
    warns = [e for e in ev if e[0] == EventType.quota_warning]
    assert [w[2] for w in warns] == [600, 300, 60]


def test_locked_or_idle_not_counted():
    lim = Limits()
    p = pol(quota_weekday_min=3)
    run(lim, p, MON, 600, locked=True)
    run(lim, p, MON, 600, idle=301)
    assert lim.counter.used_sec == 0


def test_weekend_quota():
    first, _, _ = run(Limits(), pol(quota_weekday_min=1, quota_weekend_min=3), SAT, 600)
    assert first == 240


def test_add_time_15min():
    lim = Limits()
    p = pol(quota_weekday_min=3)
    first, _, _ = run(lim, p, MON, 300)
    assert first == 240
    lim.add_time(15)
    d = lim.tick(MON + timedelta(seconds=305), 5, False, 0, p)
    assert not d.lock and d.remaining_sec == 18 * 60 - 305


def test_force_lock_unlock():
    lim, p = Limits(), pol()
    lim.force_lock()
    assert lim.tick(MON, 5, False, 0, p).lock
    lim.force_unlock()
    assert not lim.tick(MON, 5, False, 0, pol(quota_weekday_min=0)).lock


def test_new_day_resets_but_rollback_does_not():
    lim, p = Limits(), pol(quota_weekday_min=3)
    run(lim, p, MON, 300)
    # lùi 3 giờ qua nửa đêm: vẫn giữ số đã dùng
    d = lim.tick(MON - timedelta(hours=10), 5, False, 0, p)
    assert d.lock and lim.counter.used_sec == 305
    d = lim.tick(MON + timedelta(days=1), 5, False, 0, p)
    assert not d.lock and lim.counter.used_sec == 5


def test_clock_rollback_3h_no_extra_quota_and_detected():
    wall, mono = [1_000_000.0], [50.0]
    clock = Clock(wall=lambda: wall[0], mono=lambda: mono[0])
    lim, p = Limits(), pol(quota_weekday_min=3)
    run(lim, p, MON, 120)
    wall[0] -= 3 * 3600  # trẻ lùi đồng hồ 3 giờ
    mono[0] += 5
    wall[0] += 5
    d = lim.tick(MON - timedelta(hours=3), 5, False, 0, p)
    assert d.remaining_sec == 180 - 125
    assert clock.tampered() is True
    assert clock.tampered() is False  # chỉ báo một lần
    assert clock.check_server(1_000_005) is True
    assert clock.check_server(int(wall[0])) is False


def test_group_budget_independent():
    lim = Limits()
    p = pol(quota_weekday_min=60, group_budgets_min={"games": 2, "edu": 30})
    _, d, ev = run(lim, p, MON, 180, group="games")
    assert d.blocked_groups == ["games"] and not d.lock
    assert (EventType.locked, "games", 120) in ev
    assert "edu" not in lim.group_used
    run(lim, p, MON + timedelta(minutes=3), 60, group="edu")
    assert lim.group_used == {"games": 180, "edu": 60}
    assert lim.counter.used_sec == 240


def test_added_time_opens_outside_schedule_for_exactly_that_long():
    p = pol(schedule=[[False] * 48] * 7, quota_weekday_min=90)
    lim = Limits()
    assert run(lim, p, MON, 10)[1].lock
    lim.add_time(15)
    first, d, ev = run(lim, p, MON, 1200)
    assert first == 900 and "chưa phải giờ" in d.reason
    assert [e[2] for e in ev if e[0] == EventType.quota_warning] == [600, 300, 60]  # nhắc theo 15 phút, không theo hạn mức


def test_added_time_across_end_of_schedule():
    p = pol(schedule=[[s < 20 for s in range(48)]] * 7, quota_weekday_min=600)  # tới 10:00
    lim = Limits()
    lim.add_time(15)
    assert run(lim, p, MON.replace(minute=50), 1800)[0] == 900  # cho thêm lúc 9:50 thì mở tới 10:05
    lim = Limits()
    lim.add_time(15)
    assert run(lim, p, MON, 4000)[0] == 3600  # cho thêm lúc 9:00 thì vẫn khóa đúng 10:00


def test_added_time_does_not_undo_parent_lock():
    lim = Limits()
    lim.force_lock()
    lim.add_time(15)
    assert run(lim, pol(schedule=[[False] * 48] * 7), MON, 10)[1].lock
