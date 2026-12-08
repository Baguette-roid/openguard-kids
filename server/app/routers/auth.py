from datetime import timedelta

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..config import COOKIE_SECURE
from ..db import get_db
from ..deps import COOKIE, LoginRequired, any_session, check_csrf, client_ip, current_device, start_session, web_session
from ..models import Device, Parent, WebSession, now
from ..security import RateLimiter, dummy_verify, hash_password, token_hash, verify_password
from ..templating import templates

router = APIRouter(prefix="/auth", tags=["auth"])
login_limit = RateLimiter(20, 900)  # 20 lần / 15 phút / IP, chặn dò mật khẩu trên nhiều tài khoản
pw_change_limit = RateLimiter(5, 900)  # 5 lần / 15 phút / tài khoản, chặn dò mật khẩu cũ bằng phiên bị lộ
MAX_FAILS, LOCK_MIN = 5, 15


def _login_page(request: Request, error: str, status: int):
    return templates.TemplateResponse(request, "login.html", {"error": error}, status_code=status)


@router.post("/login")
def login(request: Request, email: str = Form(), password: str = Form(), db: Session = Depends(get_db)):
    if not login_limit.hit(client_ip(request)):
        return _login_page(request, "Máy này thử đăng nhập quá nhiều lần. Đợi 15 phút rồi thử lại.", 429)
    p = db.query(Parent).filter_by(email=email.strip().lower()).one_or_none()
    if p and p.locked_until and p.locked_until > now():
        return _login_page(request, f"Tài khoản đang tạm khóa {LOCK_MIN} phút vì nhập sai nhiều lần.", 423)
    ok = verify_password(password, p.pw_hash) if p else (dummy_verify(password) or False)
    if not p or not ok:
        if p:
            db.query(Parent).filter(Parent.id == p.id).update({"failed_logins": Parent.failed_logins + 1})
            db.flush()
            db.refresh(p)
            if p.failed_logins >= MAX_FAILS:
                p.failed_logins, p.locked_until = 0, now() + timedelta(minutes=LOCK_MIN)
            db.commit()
        return _login_page(request, "Email hoặc mật khẩu không đúng.", 401)
    p.failed_logins, p.locked_until = 0, None
    resp = RedirectResponse("/admin" if p.role == "admin" else "/parent", 303)
    start_session(db, resp, role=p.role, parent_id=p.id)
    return resp


@router.post("/logout")
def logout(request: Request, s: WebSession | None = Depends(web_session), _=Depends(check_csrf),
           db: Session = Depends(get_db)):
    db.delete(s)  # hủy phiên phía máy chủ, cookie cũ thành vô dụng
    db.commit()
    resp = RedirectResponse("/login", 303)
    resp.delete_cookie(COOKIE, httponly=True, secure=COOKIE_SECURE, samesite="lax")
    return resp


@router.post("/change-password")
def change_password(request: Request, old_password: str = Form(), new_password: str = Form(),
                    s: WebSession = Depends(any_session), _=Depends(check_csrf), db: Session = Depends(get_db)):
    if s.role not in ("parent", "admin") or not s.parent_id:
        raise HTTPException(403, "Không có quyền")
    if not pw_change_limit.hit(str(s.parent_id)):
        raise HTTPException(429, "Thử đổi mật khẩu quá nhiều lần, đợi 15 phút")
    p = db.get(Parent, s.parent_id)
    if not p or not verify_password(old_password, p.pw_hash):
        raise HTTPException(400, "Mật khẩu hiện tại không đúng")
    try:
        p.pw_hash = hash_password(new_password)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    # Thu hồi các phiên cũ khác của cùng tài khoản để tránh phiên bị lộ tiếp tục dùng được.
    db.query(WebSession).filter(WebSession.parent_id == p.id, WebSession.token_hash != s.token_hash).delete()
    db.commit()
    target = "/admin?saved=1" if p.role == "admin" else "/parent?saved=1"
    return RedirectResponse(target, 303)


@router.post("/child-link")
def child_link(device: Device = Depends(current_device), db: Session = Depends(get_db)):
    """Tray gọi để mở màn hình của trẻ trong trình duyệt: vé dùng một lần, sống 60 giây."""
    t = start_session(db, None, role="child-link", ttl=timedelta(seconds=60), cookie=False, child_id=device.child_id)
    return {"url": f"/auth/child?t={t}"}


@router.get("/child")
def child_enter(t: str, db: Session = Depends(get_db)):
    th = token_hash(t)
    ticket = db.get(WebSession, th)
    child_id = ticket.child_id if ticket else None
    n = (db.query(WebSession)
         .filter(WebSession.token_hash == th, WebSession.role == "child-link", WebSession.expires_at > now())
         .delete())
    if n != 1 or child_id is None:
        raise HTTPException(400, "Đường dẫn đã hết hạn, hãy bấm lại từ biểu tượng OpenGuard Kids")
    resp = RedirectResponse("/child", 303)
    start_session(db, resp, role="child-view", child_id=child_id)
    return resp


# ---- Vai trò admin: chỉ quản lý tài khoản phụ huynh, không xem dữ liệu của trẻ ----

def admin_session(s: WebSession | None = Depends(web_session)) -> WebSession:
    if not s or s.role != "admin":
        raise LoginRequired
    return s


@router.post("/parents")
def create_parent(email: str = Form(), password: str = Form(), display_name: str = Form("Bố/mẹ"),
                  s: WebSession = Depends(admin_session), _=Depends(check_csrf), db: Session = Depends(get_db)):
    email = email.strip().lower()
    if "@" not in email or db.query(Parent).filter_by(email=email).count():
        raise HTTPException(400, "Email không hợp lệ hoặc đã có tài khoản")
    try:
        pw = hash_password(password)
    except ValueError as e:
        raise HTTPException(400, str(e)) from None
    db.add(Parent(email=email, pw_hash=pw, display_name=display_name.strip()[:32] or "Bố/mẹ"))
    db.commit()
    return RedirectResponse("/admin?saved=1", 303)
