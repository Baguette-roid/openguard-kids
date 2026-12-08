"""Xác thực thiết bị (bearer token), phiên web, CSRF, quyền sở hữu và ghi nhật ký kiểm toán."""
import hmac
from datetime import timedelta

from fastapi import Depends, Header, HTTPException, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from .config import COOKIE_SECURE, SESSION_HOURS
from .db import get_db
from .models import AuditLog, Child, Device, WebSession, now
from .security import RateLimiter, new_secret, token_hash

COOKIE = "ogk_session"
device_limit = RateLimiter(120, 60)  # agent gọi ~vài lần/phút; token bị lộ không spam được /events, /heartbeat


class LoginRequired(Exception):
    """Bắt ở main.py, chuyển hướng về /login."""


def client_ip(request: Request) -> str:
    return request.client.host if request.client else ""


# ---- Thiết bị ----

def device_by_token(db: Session, token: str) -> Device | None:
    if not token:
        return None
    d = db.query(Device).filter_by(access_hash=token_hash(token), revoked=False).one_or_none()
    return d if d and d.access_expires_at and d.access_expires_at > now() else None


def current_device(authorization: str = Header(""), db: Session = Depends(get_db)) -> Device:
    device = device_by_token(db, authorization.removeprefix("Bearer ").strip())
    if not device:
        raise HTTPException(401, "Token không hợp lệ hoặc đã hết hạn")
    if not device_limit.hit(str(device.id)):
        raise HTTPException(429, "Thiết bị gửi quá nhiều yêu cầu, đợi 1 phút")
    return device


# ---- Phiên web ----

def start_session(db: Session, resp: Response, role: str, ttl: timedelta = timedelta(hours=SESSION_HOURS),
                  cookie: bool = True, **ids) -> str:
    token = new_secret()
    db.add(WebSession(token_hash=token_hash(token), role=role, csrf=new_secret(), expires_at=now() + ttl, **ids))
    db.commit()
    if cookie:
        resp.set_cookie(COOKIE, token, max_age=int(ttl.total_seconds()), httponly=True,
                        secure=COOKIE_SECURE, samesite="lax")
    return token


def web_session(request: Request, db: Session = Depends(get_db)) -> WebSession | None:
    token = request.cookies.get(COOKIE)
    s = db.get(WebSession, token_hash(token)) if token else None
    return s if s and s.role != "child-link" and s.expires_at > now() else None


def parent_session(s: WebSession | None = Depends(web_session)) -> WebSession:
    if not s or s.role != "parent":
        raise LoginRequired
    return s


def any_session(s: WebSession | None = Depends(web_session)) -> WebSession:
    if not s:
        raise LoginRequired
    return s


async def check_csrf(request: Request, s: WebSession | None = Depends(web_session)) -> None:
    sent = request.headers.get("x-csrf-token")
    if sent is None and request.headers.get("content-type", "").startswith(
            ("application/x-www-form-urlencoded", "multipart/form-data")):
        sent = (await request.form()).get("csrf")
    if not s or not sent or not hmac.compare_digest(str(sent), s.csrf):
        raise HTTPException(403, "Thiếu hoặc sai mã CSRF, hãy tải lại trang")


def parent_write(s: WebSession = Depends(parent_session), _=Depends(check_csrf)) -> WebSession:
    return s


def any_write(s: WebSession = Depends(any_session), _=Depends(check_csrf)) -> WebSession:
    return s


def owned_child(db: Session, s: WebSession, child_id: int) -> Child:
    """Chống IDOR: điều kiện sở hữu nằm ngay trong câu truy vấn."""
    q = db.query(Child).filter(Child.id == child_id)
    if s.role == "parent":
        q = q.filter(Child.parent_id == s.parent_id)
    elif s.role == "child-view":
        q = q.filter(Child.id == s.child_id)
    else:  # admin không xem dữ liệu của trẻ (chống dùng sản phẩm để theo dõi người khác)
        raise HTTPException(404, "Không tìm thấy")
    child = q.one_or_none()
    if not child:
        raise HTTPException(404, "Không tìm thấy")
    return child


# ---- Nhật ký kiểm toán ----

def audit(db: Session, request: Request, child_id: int | None, action: str, old: str = "", new: str = "",
          s: WebSession | None = None, actor: str = "") -> None:
    if s and s.parent:
        actor = f"{s.parent.display_name} · {s.parent.email}"
    db.add(AuditLog(child_id=child_id, actor=actor, ip=client_ip(request), action=action[:64],
                    old_value=old, new_value=new))
