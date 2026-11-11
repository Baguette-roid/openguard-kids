from fastapi import APIRouter, HTTPException

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("")
def todo():
    # TODO(An): đăng nhập Argon2id, khóa 15 phút sau 5 lần sai, rate limit IP, session cookie, CSRF, TOTP (điểm cộng)
    raise HTTPException(501, "Chưa hiện thực")
