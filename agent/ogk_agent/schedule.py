from datetime import datetime


def allowed_now(schedule: list[list[bool]], now: datetime) -> bool:
    """Ma trận 7×48: [thứ, 0 = Thứ Hai][khung 30 phút]."""
    slot = now.hour * 2 + (1 if now.minute >= 30 else 0)
    return schedule[now.weekday()][slot]
