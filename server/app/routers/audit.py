from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get("")
def todo():
    # TODO(An): nhật ký thay đổi, phụ huynh và trẻ (child-view) đều xem được
    raise HTTPException(501, "Chưa hiện thực")
