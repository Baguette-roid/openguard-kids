import time
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from shared.schemas import Command, Heartbeat, HeartbeatReply

from ..config import TZ
from ..db import get_db
from ..deps import current_device
from ..models import CommandRow, Device, PolicyRow, now

router = APIRouter(tags=["heartbeat"])


@router.post("/heartbeat", response_model=HeartbeatReply)
def heartbeat(hb: Heartbeat, device: Device = Depends(current_device), db: Session = Depends(get_db)):
    if hb.device_id != str(device.id):
        raise HTTPException(403, "device_id không khớp token")
    device.last_seen = now()
    device.locked, device.policy_version = hb.locked, hb.policy_version
    device.used_sec, device.used_day = max(0, hb.used_sec), datetime.now(TZ).date().isoformat()
    device.bonus_sec, device.open_sec = hb.bonus_sec, hb.open_sec
    latest = (db.query(PolicyRow.version).filter_by(child_id=device.child_id)
              .order_by(PolicyRow.version.desc()).limit(1).scalar() or 0)
    pending = db.query(CommandRow).filter_by(device_id=device.id, delivered=False).all()
    for c in pending:
        c.delivered = True
    db.commit()
    return HeartbeatReply(
        server_ts=int(time.time()),  # agent đối chiếu để phát hiện chỉnh đồng hồ
        policy_version=latest,
        commands=[Command(id=c.id, kind=c.kind, minutes=c.minutes) for c in pending],
    )
