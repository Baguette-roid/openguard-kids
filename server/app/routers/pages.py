"""Trang HTML cho phụ huynh, trẻ và admin (Jinja2). Mọi dữ liệu lọc theo phiên đăng nhập (chống IDOR)."""
from datetime import timezone

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from shared.constants import ALWAYS_ALLOW_DOMAINS

from .. import labels
from ..config import TZ
from ..db import get_db
from ..deps import any_session, owned_child, parent_session, web_session
from ..models import Child, ChildRequest, CommandRow, Device, PairingCode, Parent, WebSession, now
from ..templating import templates
from .audit import entries
from .auth import admin_session
from .policy import explain_block, latest_policy
from .reports import build_report

router = APIRouter(include_in_schema=False)


def _local(dt) -> str:
    return dt.replace(tzinfo=timezone.utc).astimezone(TZ).strftime("%d/%m %H:%M")  # CSDL lưu UTC không kèm múi giờ


def _requests(db: Session, child: Child) -> tuple[list[dict], list[dict]]:
    rows = (db.query(ChildRequest).filter_by(child_id=child.id)
            .order_by(ChildRequest.id.desc()).limit(50).all())
    items = [dict(id=r.id, child=child.name, kind=labels.KIND_NAMES[r.kind], subject=r.subject, note=r.note,
                  status=r.status, result=labels.STATUS_NAMES[r.status], reply=r.reply,
                  at=_local(r.created_at)) for r in rows]
    return [i for i in items if i["status"] == "pending"], [i for i in items if i["status"] != "pending"]


def _render(request: Request, name: str, s: WebSession, child: Child, db: Session, **ctx):
    r = build_report(db, child)
    pending, done = _requests(db, child)
    kid = dict(id=child.id, name=child.name, quota_min=r["quota_today_min"], used_min=r["used_today_min"],
               locked=r["locked"], closed=r["closed"])
    return templates.TemplateResponse(request, name, {
        "child": kid, "r": r, "L": labels, "csrf": s.csrf, "role": s.role,
        "pending": pending, "done": done, "left_min": max(0, kid["quota_min"] - kid["used_min"]),
        "saved": "saved" in request.query_params, **ctx})


def _parent_page(request: Request, name: str, s: WebSession, db: Session, extra=lambda child: {}, **ctx):
    children = db.query(Child).filter_by(parent_id=s.parent_id).order_by(Child.id).all()
    if not children:
        return templates.TemplateResponse(request, "parent/first_child.html", {"csrf": s.csrf})
    cid = request.path_params.get("child_id") or request.query_params.get("child")
    child = next((c for c in children if str(c.id) == cid), children[0])
    return _render(request, name, s, child, db, children=[dict(id=c.id, name=c.name) for c in children],
                   **extra(child), **ctx)


def _child_of(request: Request, s: WebSession, db: Session) -> Child:
    if s.role == "child-view":
        return owned_child(db, s, s.child_id)
    cid = request.query_params.get("child", "")
    if cid.isdigit():
        return owned_child(db, s, int(cid))
    first = db.query(Child.id).filter_by(parent_id=s.parent_id).order_by(Child.id).limit(1).scalar()
    return owned_child(db, s, first or 0)


@router.get("/")
def home(s: WebSession | None = Depends(web_session)):
    target = {"parent": "/parent", "child-view": "/child", "admin": "/admin"}
    return RedirectResponse(target.get(s.role, "/login") if s else "/login")


@router.get("/login")
def login(request: Request, s: WebSession | None = Depends(web_session)):
    if s:
        return home(s)
    return templates.TemplateResponse(request, "login.html", {})


@router.get("/parent")
def overview(request: Request, s=Depends(parent_session), db: Session = Depends(get_db)):
    return _parent_page(request, "parent/overview.html", s, db, active="overview", extra=lambda c: {
        "waiting": db.query(CommandRow).filter(CommandRow.delivered.is_(False), CommandRow.device_id.in_(
            [d.id for d in c.devices if not d.revoked])).first() is not None})


def rules_page(request: Request, s: WebSession, db: Session, draft: dict | None = None, typed={}, **ctx):
    """draft: những gì phụ huynh vừa nhập, hiện lại khi lưu bị lỗi."""
    return _parent_page(request, "parent/rules.html", s, db, active="rules", always_allow=ALWAYS_ALLOW_DOMAINS,
                        extra=lambda c: {"p": draft or latest_policy(db, c).model_dump(mode="json")}, typed=typed, **ctx)


@router.get("/parent/rules")
def rules(request: Request, s=Depends(parent_session), db: Session = Depends(get_db)):
    return rules_page(request, s, db)


@router.get("/parent/requests")
def requests_(request: Request, s=Depends(parent_session), db: Session = Depends(get_db)):
    return _parent_page(request, "parent/requests.html", s, db, active="requests")


@router.get("/parent/audit")
def audit(request: Request, s=Depends(parent_session), db: Session = Depends(get_db)):
    return _parent_page(request, "parent/audit.html", s, db, active="audit",
                        extra=lambda c: {"audit": entries(db, c, for_parent=True)})


def _devices(db: Session, child: Child) -> dict:
    latest = latest_policy(db, child).version
    devs = [dict(id=d.id, hostname=d.hostname, policy_version=d.policy_version, latest=latest,
                 online=d.online,
                 last_seen=_local(d.last_seen) if d.last_seen else "chưa liên lạc")
            for d in db.query(Device).filter_by(child_id=child.id, revoked=False).order_by(Device.id)]
    pc = (db.query(PairingCode).filter(PairingCode.child_id == child.id, PairingCode.used.is_(False),
                                       PairingCode.expires_at > now())
          .order_by(PairingCode.expires_at.desc()).first())
    pairing = dict(code=pc.code, ttl_sec=int((pc.expires_at - now()).total_seconds())) if pc else None
    return {"devices": devs, "pairing": pairing}


@router.get("/parent/devices")
def devices(request: Request, s=Depends(parent_session), db: Session = Depends(get_db)):
    return _parent_page(request, "parent/devices.html", s, db, active="devices", extra=lambda c: _devices(db, c))


@router.get("/child")
def child_today(request: Request, s=Depends(any_session), db: Session = Depends(get_db)):
    return _render(request, "child/today.html", s, _child_of(request, s, db), db, active="today")


@router.get("/child/privacy")
def child_privacy(request: Request, s=Depends(any_session), db: Session = Depends(get_db)):
    return _render(request, "child/privacy.html", s, _child_of(request, s, db), db, active="privacy")


@router.get("/child/log")
def child_log(request: Request, s=Depends(any_session), db: Session = Depends(get_db)):
    child = _child_of(request, s, db)
    return _render(request, "child/log.html", s, child, db, active="log",
                   audit=entries(db, child, for_parent=False))


@router.get("/blocked")
def blocked(request: Request, subject: str = "", s=Depends(any_session), db: Session = Depends(get_db)):
    child = _child_of(request, s, db)
    subject = subject.strip().lower()[:253]
    policy = latest_policy(db, child)
    return _render(request, "blocked.html", s, child, db, subject=subject,
                   reason=explain_block(policy, subject), author=policy.rule_author)


@router.get("/admin")
def admin(request: Request, s=Depends(admin_session), db: Session = Depends(get_db)):
    parents = db.query(Parent).order_by(Parent.id).all()
    return templates.TemplateResponse(request, "admin.html", {
        "csrf": s.csrf, "parents": parents, "saved": "saved" in request.query_params})
