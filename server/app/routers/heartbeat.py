import time

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from shared.schemas import Command, Heartbeat, HeartbeatReply

from ..db import get_db
from ..deps import current_device
from ..models import CommandRow, Device, PolicyRow, now

router = APIRouter(tags=["heartbeat"])


@router.post("/heartbeat", response_model=HeartbeatReply)
def heartbeat(hb: Heartbeat, device: Device = Depends(current_device), db: Session = Depends(get_db)):
    device.last_seen = now()
    latest = (db.query(PolicyRow.version).filter_by(child_id=device.child_id)
              .order_by(PolicyRow.version.desc()).limit(1).scalar() or 0)
    pending = db.query(CommandRow).filter_by(device_id=device.id, delivered=False).all()
    for c in pending:
        c.delivered = True
    db.commit()
    return HeartbeatReply(
        server_ts=int(time.time()),
        policy_version=latest,
        commands=[Command(id=c.id, kind=c.kind, minutes=c.minutes) for c in pending],
    )
