from datetime import timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from shared.constants import ACCESS_TOKEN_TTL_SEC, PAIRING_TTL_SEC
from shared.schemas import EnrollRequest, RefreshRequest, TokenPair

from ..db import get_db
from ..deps import audit, client_ip, owned_child, parent_write
from ..models import Child, Device, PairingCode, WebSession, now
from ..security import RateLimiter, new_pairing_code, new_secret, token_hash

router = APIRouter(tags=["enroll"])
enroll_limit = RateLimiter(10, 600)  # chống dò mã ghép đôi


def issue_tokens(d: Device) -> TokenPair:
    """Cấp cặp token mới; refresh cũ mất hiệu lực ngay (xoay vòng). Server chỉ giữ bản băm."""
    access, refresh = new_secret(), new_secret()
    d.access_hash, d.access_expires_at = token_hash(access), now() + timedelta(seconds=ACCESS_TOKEN_TTL_SEC)
    d.secret_hash = token_hash(refresh)
    return TokenPair(device_id=str(d.id), access_token=access, refresh_token=refresh, policy_key=d.policy_key)


@router.post("/enroll/code")
def make_code(request: Request, child_id: int = Form(), consent: bool = Form(False),
              s: WebSession = Depends(parent_write), db: Session = Depends(get_db)):
    if not consent:
        raise HTTPException(400, "Cần đánh dấu xác nhận đồng ý trước khi tạo mã")
    child = owned_child(db, s, child_id)
    db.add(PairingCode(code=new_pairing_code(), child_id=child.id,
                       expires_at=now() + timedelta(seconds=PAIRING_TTL_SEC)))
    audit(db, request, child.id, "Tạo mã ghép đôi", "", "Cha mẹ xác nhận đồng ý (Nghị định 13/2023)", s=s)
    db.commit()
    return RedirectResponse(f"/parent/devices?child={child.id}", 303)


@router.post("/enroll", response_model=TokenPair)
def enroll(req: EnrollRequest, request: Request, db: Session = Depends(get_db)):
    if not enroll_limit.hit(client_ip(request)):
        raise HTTPException(429, "Thử quá nhiều lần, đợi 10 phút")
    code = req.code.strip().upper().replace(" ", "")
    # Một câu UPDATE có điều kiện: hai agent dùng cùng mã thì chỉ một bên thắng.
    n = (db.query(PairingCode).filter(PairingCode.code == code, PairingCode.used.is_(False),
                                      PairingCode.expires_at > now()).update({"used": True}))
    if n != 1:
        raise HTTPException(400, "Mã không đúng, đã dùng hoặc đã hết hạn")
    child = db.get(Child, db.get(PairingCode, code).child_id)
    d = Device(child_id=child.id, fingerprint=req.fingerprint[:128], hostname=req.hostname[:128],
               secret_hash="", policy_key=new_secret())
    db.add(d)
    db.flush()
    pair = issue_tokens(d)
    audit(db, request, child.id, "Ghép đôi thiết bị", "", d.hostname, actor=f"Máy {d.hostname}")
    db.commit()
    return pair


@router.post("/enroll/refresh", response_model=TokenPair)
def refresh(req: RefreshRequest, db: Session = Depends(get_db)):
    d = db.query(Device).filter_by(secret_hash=token_hash(req.refresh_token), revoked=False).one_or_none()
    if not req.refresh_token or not d:
        raise HTTPException(401, "Refresh token không hợp lệ hoặc thiết bị đã bị gỡ")
    pair = issue_tokens(d)
    db.commit()
    return pair


@router.post("/devices/{device_id}/revoke")
def revoke(device_id: int, request: Request, s: WebSession = Depends(parent_write), db: Session = Depends(get_db)):
    d = (db.query(Device).join(Child).filter(Device.id == device_id, Child.parent_id == s.parent_id)
         .one_or_none())
    if not d:
        raise HTTPException(404, "Không tìm thấy")
    d.revoked, d.access_hash, d.secret_hash = True, "", ""
    audit(db, request, d.child_id, "Gỡ thiết bị", d.hostname, "", s=s)
    db.commit()
    return RedirectResponse(f"/parent/devices?child={d.child_id}&saved=1", 303)
