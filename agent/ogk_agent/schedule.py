from datetime import datetime


def allowed_now(schedule: list[list[bool]], now: datetime) -> bool:
    slot = now.hour * 2 + (1 if now.minute >= 30 else 0)
    return schedule[now.weekday()][slot]
