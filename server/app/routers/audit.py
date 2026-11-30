"""NT5: nhật ký thay đổi luật. Phụ huynh thấy đủ; trẻ (child-view) thấy cùng nội dung trừ IP và email."""
from datetime import timezone

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..config import TZ
from ..db import get_db
from ..deps import any_session, owned_child
from ..models import AuditLog, Child, WebSession

router = APIRouter(prefix="/audit", tags=["audit"])


def entries(db: Session, child: Child, for_parent: bool, limit: int = 100) -> list[dict]:
    rows = (db.query(AuditLog).filter_by(child_id=child.id).order_by(AuditLog.id.desc()).limit(limit).all())
    out = []
    for a in rows:
        who = a.actor if for_parent else a.actor.split(" · ")[0]
        what = a.action[0].lower() + a.action[1:]
        kid_text = (f"{who} đổi {what}: {a.old_value} → {a.new_value}." if a.old_value
                    else f"{who}: {what}{' — ' + a.new_value if a.new_value else ''}.")
        e = dict(at=a.ts.replace(tzinfo=timezone.utc).astimezone(TZ).strftime("%d/%m %H:%M"), who=who,
                 what=a.action, old=a.old_value, new=a.new_value, kid_text=kid_text)
        if for_parent:
            e["ip"] = a.ip
        out.append(e)
    return out


@router.get("/{child_id}")
def audit_log(child_id: int, s: WebSession = Depends(any_session), db: Session = Depends(get_db)):
    return entries(db, owned_child(db, s, child_id), for_parent=s.role == "parent")
