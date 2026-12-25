"""Thêm trẻ (1 phụ huynh : n trẻ), "Xóa toàn bộ dữ liệu của con tôi" và tác vụ xóa dữ liệu quá 90 ngày (F3)."""
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from shared.constants import RETENTION_DAYS
from shared.schemas import CommandKind

from ..db import get_db
from ..deps import audit, owned_child, parent_write
from ..models import AuditLog, Child, ChildRequest, CommandRow, EventRow, PairingCode, WebSession, now
from .commands import push, queue

router = APIRouter(tags=["children"])


@router.post("/children")
def add_child(request: Request, name: str = Form(), birth_year: int = Form(),
              s: WebSession = Depends(parent_write), db: Session = Depends(get_db)):
    name = name.strip()[:64]
    if not name or not 2005 <= birth_year <= datetime.now().year:
        raise HTTPException(400, "Tên hoặc năm sinh không hợp lệ")
    child = Child(parent_id=s.parent_id, name=name, birth_year=birth_year)
    db.add(child)
    db.flush()
    audit(db, request, child.id, "Thêm hồ sơ của con", "", f"Năm sinh {birth_year}", s=s)
    db.commit()
    return RedirectResponse(f"/parent/devices?child={child.id}&saved=1", 303)


@router.post("/children/{child_id}/wipe")
async def wipe(child_id: int, request: Request, confirm: bool = Form(False),
               s: WebSession = Depends(parent_write), db: Session = Depends(get_db)):
    if not confirm:
        raise HTTPException(400, "Cần đánh dấu xác nhận")
    child = owned_child(db, s, child_id)
    device_ids = [d.id for d in child.devices]
    for model in (EventRow, ChildRequest, AuditLog):
        db.query(model).filter(model.child_id == child.id).delete()
    db.query(CommandRow).filter(CommandRow.device_id.in_(device_ids)).delete()
    for d in child.devices:
        d.used_sec, d.bonus_sec, d.open_sec, d.used_day = 0, 0, 0, ""
    # Giữ lại đúng một dòng để chứng minh việc xóa đã xảy ra (ai, lúc nào).
    audit(db, request, child.id, "Xóa toàn bộ dữ liệu", "", "Sự kiện, yêu cầu, nhật ký", s=s)
    await push(db, queue(db, child, CommandKind.wipe))  # agent xóa bộ đệm của mình khi nhận lệnh
    return RedirectResponse(f"/parent/devices?child={child.id}&saved=1", 303)


def purge(db: Session) -> int:
    """Xóa dữ liệu cá nhân quá RETENTION_DAYS và rác hết hạn. Trả số dòng đã xóa."""
    cutoff = now() - timedelta(days=RETENTION_DAYS)
    n = db.query(EventRow).filter(EventRow.ts < int((datetime.now() - timedelta(days=RETENTION_DAYS)).timestamp())).delete()
    n += db.query(ChildRequest).filter(ChildRequest.created_at < cutoff).delete()
    n += db.query(AuditLog).filter(AuditLog.ts < cutoff).delete()
    n += db.query(CommandRow).filter(CommandRow.created_at < cutoff).delete()
    n += db.query(WebSession).filter(WebSession.expires_at < now()).delete()
    n += db.query(PairingCode).filter(PairingCode.expires_at < now()).delete()
    db.commit()
    return n
