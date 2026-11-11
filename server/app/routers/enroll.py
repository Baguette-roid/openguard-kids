from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/enroll", tags=["enroll"])


@router.get("")
def todo():
    # TODO(An): tạo mã ghép 8 ký tự hạn 10 phút; POST nhận code + fingerprint -> TokenPair
    raise HTTPException(501, "Chưa hiện thực")
