from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from shared.schemas import EventBatch

from ..db import get_db
from ..deps import current_device
from ..models import Device, EventRow

router = APIRouter(prefix="/events", tags=["events"])


@router.post("")
def ingest(batch: EventBatch, device: Device = Depends(current_device), db: Session = Depends(get_db)):
    rows = []
    for e in batch.events:
        if e.device_id != str(device.id):
            raise HTTPException(403, "device_id không khớp token")
        rows.append({**e.model_dump(exclude={"device_id", "child_id"}), "type": e.type.value,
                     "device_id": device.id, "child_id": device.child_id})
    if rows:
        stmt = insert(EventRow).values(rows).on_conflict_do_nothing(index_elements=["idem_key"])
        inserted = db.execute(stmt).rowcount
        db.commit()
    else:
        inserted = 0
    return {"accepted": inserted, "duplicates": len(rows) - inserted}
