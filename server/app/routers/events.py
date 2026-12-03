import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.orm import Session

from shared.schemas import EventBatch

from ..config import DB_URL
from ..db import get_db
from ..deps import current_device
from ..models import Device, EventRow

router = APIRouter(prefix="/events", tags=["events"])


@router.post("")
def ingest(batch: EventBatch, device: Device = Depends(current_device), db: Session = Depends(get_db)):
    max_ts = int(time.time()) + 300
    rows = []
    for e in batch.events:
        if e.device_id != str(device.id):
            raise HTTPException(403, "device_id không khớp token")
        data = e.model_dump(exclude={"device_id", "child_id"})
        data["ts"] = min(data["ts"], max_ts)  # chống đặt ts tương lai để né tác vụ xóa 90 ngày
        rows.append({**data, "type": e.type.value, "device_id": device.id, "child_id": device.child_id})
    if rows:
        if DB_URL.startswith("sqlite"):
            stmt = sqlite_insert(EventRow).values(rows).on_conflict_do_nothing(index_elements=["idem_key"])
            inserted = db.execute(stmt).rowcount
        else:
            existing = {k for (k,) in db.query(EventRow.idem_key)
                        .filter(EventRow.idem_key.in_([r["idem_key"] for r in rows])).all()}
            new_rows = [EventRow(**r) for r in rows if r["idem_key"] not in existing]
            db.add_all(new_rows)
            inserted = len(new_rows)
        db.commit()
    else:
        inserted = 0
    return {"accepted": inserted, "duplicates": len(rows) - inserted}
