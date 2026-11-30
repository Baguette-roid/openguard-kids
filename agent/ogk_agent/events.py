"""Tạo sự kiện đúng lược đồ 7 trường + idem_key (shared.schemas.Event)."""

import time
import uuid

from shared.schemas import Event, EventType


def make_event(type: EventType, subject: str, *, device_id: str, child_id: str, policy_id: int,
               duration_sec: int = 0, ts: int | None = None) -> Event:
    return Event(idem_key=uuid.uuid4().hex, ts=int(time.time()) if ts is None else ts,
                 device_id=device_id, child_id=child_id, type=type, subject=subject,
                 duration_sec=duration_sec, policy_id=policy_id)
