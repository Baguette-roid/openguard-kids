from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("")
def todo():
    # TODO(An): tổng hợp theo ngày/tuần, top 10 app/miền, xuất CSV/PDF
    raise HTTPException(501, "Chưa hiện thực")
