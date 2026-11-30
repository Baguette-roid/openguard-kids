import hashlib
import hmac
import secrets
import time
from collections import defaultdict, deque

from passlib.hash import argon2

from shared.schemas import Policy, SignedPolicy


def hash_password(pw: str) -> str:
    if len(pw) < 10:
        raise ValueError("Mật khẩu tối thiểu 10 ký tự")
    return argon2.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return argon2.verify(pw, hashed)
    except ValueError:  # hash hỏng/không phải argon2
        return False


def new_secret(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def token_hash(token: str) -> str:
    # Token ngẫu nhiên 256 bit nên SHA-256 là đủ; Argon2 chỉ cần cho mật khẩu do người đặt.
    return hashlib.sha256(token.encode()).hexdigest()


def new_pairing_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


def sign_policy(policy: Policy, key: str) -> SignedPolicy:
    sig = hmac.new(key.encode(), policy.model_dump_json().encode(), hashlib.sha256).hexdigest()
    return SignedPolicy(policy=policy, sig=sig)


def verify_policy(sp: SignedPolicy, key: str) -> bool:
    expected = hmac.new(key.encode(), sp.policy.model_dump_json().encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sp.sig)


class RateLimiter:
    """Cửa sổ trượt: tối đa `limit` lần mỗi `window` giây cho mỗi khóa (thường là IP).

    shortcut: đếm trong RAM của một tiến trình; chạy nhiều worker uvicorn thì chuyển sang bảng SQLite.
    """

    def __init__(self, limit: int, window: int):
        self.limit, self.window = limit, window
        self.hits: dict[str, deque] = defaultdict(deque)

    def hit(self, key: str) -> bool:
        t, q = time.monotonic(), self.hits[key]
        while q and q[0] <= t - self.window:
            q.popleft()
        if len(q) >= self.limit:
            return False
        q.append(t)
        return True
