"""Kiểm tra thời khóa biểu sử dụng thiết bị (Schedule):
- Mỗi ngày chia làm 48 khung (slots), mỗi khung 30 phút.
- 7 ngày trong tuần: Thứ 2 (index 0) đến Chủ Nhật (index 6).
- Kiểm tra cho phép tại thời điểm hiện tại và tính thời gian còn lại đến khung giờ được phép tiếp theo.
"""

from datetime import datetime, timedelta

from shared.constants import SLOTS_PER_DAY


def get_current_slot(now: datetime) -> tuple[int, int]:
    """Trả về (weekday, slot_index) của thời điểm `now`.

    weekday: 0 (Thứ Hai) .. 6 (Chủ Nhật).
    slot_index: 0 (00:00-00:30) .. 47 (23:30-24:00).
    """
    weekday = now.weekday()
    slot = now.hour * 2 + (1 if now.minute >= 30 else 0)
    return weekday, slot


def allowed_now(schedule: list[list[bool]], now: datetime) -> bool:
    """Kiểm tra xem tại thời điểm `now`, lịch biểu có cho phép sử dụng hay không."""
    if not schedule or len(schedule) < 7:
        return True  # Nếu không có lịch, mặc định cho phép

    weekday, slot = get_current_slot(now)
    if slot >= len(schedule[weekday]):
        return True

    return bool(schedule[weekday][slot])


def seconds_until_next_allowed(schedule: list[list[bool]], now: datetime) -> int:
    """Tính số giây còn lại cho tới khung giờ được phép sử dụng tiếp theo.

    - Nếu hiện tại đang được phép: trả về 0.
    - Nếu không có khung giờ nào được phép trong toàn bộ 7 ngày: trả về -1.
    """
    if allowed_now(schedule, now):
        return 0

    # Tìm mốc bắt đầu của khung giờ hiện tại
    if now.minute < 30:
        current_slot_start = now.replace(minute=0, second=0, microsecond=0)
    else:
        current_slot_start = now.replace(minute=30, second=0, microsecond=0)

    # Quét tối đa 7 ngày (7 * 48 slots = 336 bước 30 phút)
    total_slots = 7 * SLOTS_PER_DAY
    for step in range(1, total_slots + 1):
        future_dt = current_slot_start + timedelta(minutes=30 * step)
        w, s = get_current_slot(future_dt)
        if schedule and w < len(schedule) and s < len(schedule[w]) and schedule[w][s]:
            diff = (future_dt - now).total_seconds()
            return max(0, int(diff))

    return -1
