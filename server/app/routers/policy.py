from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/policy", tags=["policy"])


@router.get("")
def todo():
    # TODO(An): GET /policy ký HMAC, PUT cập nhật tăng version + ghi audit
    raise HTTPException(501, "Chưa hiện thực")
