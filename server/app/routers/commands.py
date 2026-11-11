from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/commands", tags=["commands"])


@router.get("")
def todo():
    # TODO(An): lệnh khẩn qua WebSocket < 5 giây (lock/unlock/add_time)
    raise HTTPException(501, "Chưa hiện thực")
