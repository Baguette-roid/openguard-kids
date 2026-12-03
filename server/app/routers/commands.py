"""Lệnh khẩn (khóa / mở khóa / +15 phút / xóa bộ đệm): đẩy qua WebSocket, heartbeat là đường dự phòng."""
import asyncio

from fastapi import APIRouter, Depends, Form, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from shared.schemas import Command, CommandKind

from ..db import SessionLocal, get_db
from ..deps import audit, device_by_token, owned_child, parent_write
from ..labels import COMMAND_NAMES
from ..models import Child, CommandRow, WebSession

router = APIRouter(tags=["commands"])
# shortcut: kết nối giữ trong RAM của một tiến trình; nhiều worker thì cần pub/sub (vd Redis).
conns: dict[int, set[WebSocket]] = {}


async def close_device(device_id: int, code: int = 4401) -> None:
    """Ngắt mọi kết nối WebSocket đang mở của thiết bị bị thu hồi."""
    for ws in list(conns.pop(device_id, ())):
        try:
            await ws.close(code=code)
        except Exception:
            pass


def queue(db: Session, child: Child, kind: CommandKind, minutes: int = 0) -> list[CommandRow]:
    rows = [CommandRow(device_id=d.id, kind=kind.value, minutes=minutes) for d in child.devices if not d.revoked]
    db.add_all(rows)
    db.flush()
    return rows


async def push(db: Session, rows: list[CommandRow]) -> None:
    """Gửi ngay cho agent đang nối WebSocket; lệnh không gửi được sẽ đi theo heartbeat kế tiếp."""
    for r in rows:
        for ws in list(conns.get(r.device_id, ())):
            try:
                await ws.send_json(Command(id=r.id, kind=r.kind, minutes=r.minutes).model_dump(mode="json"))
                r.delivered = True
            except Exception:  # kết nối đã chết; heartbeat sẽ mang lệnh đi
                conns[r.device_id].discard(ws)
    db.commit()


@router.post("/commands/{child_id}")
async def send_command(child_id: int, request: Request, cmd: CommandKind = Form(),
                       s: WebSession = Depends(parent_write), db: Session = Depends(get_db)):
    if cmd == CommandKind.wipe:
        raise HTTPException(400, "Dùng nút Xóa toàn bộ dữ liệu")
    child = owned_child(db, s, child_id)
    rows = queue(db, child, cmd, 15 if cmd == CommandKind.add_time else 0)
    audit(db, request, child.id, "Lệnh khẩn", "", COMMAND_NAMES[cmd.value], s=s)
    await push(db, rows)
    return RedirectResponse(f"/parent?child={child.id}&saved=1", 303)


@router.websocket("/commands/ws")
async def commands_ws(ws: WebSocket):
    token = ws.headers.get("authorization", "").removeprefix("Bearer ").strip()
    with SessionLocal() as db:
        device = device_by_token(db, token)
        device_id = device.id if device else None
    await ws.accept()
    if device_id is None:
        await ws.close(code=4401)
        return
    conns.setdefault(device_id, set()).add(ws)
    try:
        while True:
            try:
                await asyncio.wait_for(ws.receive_text(), timeout=60.0)
            except asyncio.TimeoutError:
                pass
            with SessionLocal() as db:
                if device_by_token(db, token) is None:
                    await ws.close(code=4401)
                    break
    except WebSocketDisconnect:
        pass
    finally:
        conns.get(device_id, set()).discard(ws)
