from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from .db import get_db
from .models import Device


def current_device(authorization: str = Header(""), db: Session = Depends(get_db)) -> Device:
    # TODO(An): thay bằng JWT/token truy cập 15 phút + kiểm tra danh sách thu hồi
    token = authorization.removeprefix("Bearer ").strip()
    if not token.startswith("dev-"):
        raise HTTPException(401, "Token không hợp lệ")
    device = db.get(Device, int(token.removeprefix("dev-")))
    if not device or device.revoked:
        raise HTTPException(401, "Thiết bị không hợp lệ")
    return device
