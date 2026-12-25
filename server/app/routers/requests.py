"""NT3: "Xin thêm giờ" và "Em nghĩ trang này bị chặn nhầm". Mọi yêu cầu được ghi nhận và có phản hồi."""
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from shared.schemas import Action, AppRule, ChildRequestIn, ChildRequestOut, CommandKind, DOMAIN_RE, RequestKind

from ..db import get_db
from ..deps import any_write, audit, current_device, owned_child, parent_write
from ..labels import KIND_NAMES, STATUS_NAMES
from ..models import Child, ChildRequest, WebSession
from .commands import push, queue
from .policy import latest_policy, save_policy

router = APIRouter(tags=["requests"])
MAX_PENDING = 10  # chống spam: trẻ bấm liên tục không làm ngập danh sách của phụ huynh


def create(db: Session, child_id: int, req: ChildRequestIn) -> ChildRequest:
    subject, note = req.subject.strip().lower(), req.note.strip()
    waiting = db.query(ChildRequest).filter_by(child_id=child_id, status="pending")
    if same := waiting.filter_by(kind=req.kind.value, subject=subject).first():  # bấm lại: giữ một yêu cầu, lấy lời nhắn mới
        same.note = note or same.note
        db.commit()
        return same
    if waiting.count() >= MAX_PENDING:
        raise HTTPException(429, "Em đã gửi nhiều yêu cầu, hãy chờ bố mẹ trả lời nhé")
    r = ChildRequest(child_id=child_id, kind=req.kind.value, subject=subject, note=note)
    db.add(r)
    db.commit()
    return r


def out(r: ChildRequest) -> ChildRequestOut:
    return ChildRequestOut(id=r.id, kind=r.kind, subject=r.subject, note=r.note, status=r.status, reply=r.reply)


@router.post("/requests", response_model=ChildRequestOut)
def from_device(req: ChildRequestIn, device=Depends(current_device), db: Session = Depends(get_db)):
    return out(create(db, device.child_id, req))


@router.get("/requests", response_model=list[ChildRequestOut])
def mine(device=Depends(current_device), db: Session = Depends(get_db)):
    rows = (db.query(ChildRequest).filter_by(child_id=device.child_id)
            .order_by(ChildRequest.id.desc()).limit(20).all())
    return [out(r) for r in rows]


@router.post("/child/requests")
def from_web(child_id: int = Form(), kind: RequestKind = Form(), subject: str = Form(""), note: str = Form(""),
             s: WebSession = Depends(any_write), db: Session = Depends(get_db)):
    child = owned_child(db, s, child_id)
    try:
        create(db, child.id, ChildRequestIn(kind=kind, subject=subject, note=note))
    except ValidationError as e:
        raise HTTPException(400, "Yêu cầu không hợp lệ") from e
    return RedirectResponse(f"/child?child={child.id}&saved=1", 303)


@router.post("/requests/{rid}/decide")
async def decide(rid: int, request: Request, decision: str = Form(), reply: str = Form(""), back: str = Form(""),
                 s: WebSession = Depends(parent_write), db: Session = Depends(get_db)):
    if decision not in ("grant", "deny"):
        raise HTTPException(400, "Quyết định không hợp lệ")
    r = (db.query(ChildRequest).join(Child)
         .filter(ChildRequest.id == rid, Child.parent_id == s.parent_id, ChildRequest.status == "pending")
         .one_or_none())
    if not r:
        raise HTTPException(404, "Không tìm thấy yêu cầu đang chờ")
    new_status = "granted" if decision == "grant" else "denied"
    updated = (db.query(ChildRequest)
               .filter(ChildRequest.id == rid, ChildRequest.status == "pending")
               .update({"status": new_status, "reply": reply.strip()[:200]}))
    if updated != 1:
        raise HTTPException(409, "Yêu cầu đã được xử lý trước đó")
    db.refresh(r)
    child = db.get(Child, r.child_id)
    rows = []
    if decision == "grant" and r.kind == "more_time":
        rows = queue(db, child, CommandKind.add_time, 15)
    elif decision == "grant" and r.kind == "unblock" and r.subject:
        p = latest_policy(db, child)
        subj = r.subject.strip().lower().rstrip(".")
        if DOMAIN_RE.match(subj):
            save_policy(db, request, s, child, p.model_copy(update={
                "allowed_domains": sorted({*p.allowed_domains, subj}),
                "blocked_domains": [d for d in p.blocked_domains if d != subj]}))
        elif p.app_mode == Action.allow:
            save_policy(db, request, s, child, p.model_copy(update={
                "app_rules": [a for a in p.app_rules if a.name.lower() != subj]}))
        else:
            if not any(a.name.lower() == subj for a in p.app_rules):
                save_policy(db, request, s, child, p.model_copy(update={
                    "app_rules": [*p.app_rules, AppRule(name=subj[:128])]}))
    audit(db, request, child.id, f"Trả lời: {KIND_NAMES[r.kind]}", r.subject, STATUS_NAMES[r.status], s=s)
    await push(db, rows)  # commit luôn cả quyết định
    return RedirectResponse(f"/parent{'' if back == 'overview' else '/requests'}?child={child.id}&saved=1", 303)
