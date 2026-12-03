import hashlib
import hmac
import secrets
import threading
import time
from collections import defaultdict, deque

from passlib.hash import argon2

from shared.schemas import Policy, SignedPolicy

MAX_PASSWORD_LEN = 128
_DUMMY_HASH = argon2.hash("dummy-password-for-timing-equalization")


def hash_password(pw: str) -> str:
    if len(pw) < 10:
        raise ValueError("Mật khẩu tối thiểu 10 ký tự")
    if len(pw) > MAX_PASSWORD_LEN:
        raise ValueError(f"Mật khẩu tối đa {MAX_PASSWORD_LEN} ký tự")
    return argon2.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    if len(pw) > MAX_PASSWORD_LEN:
        return False
    try:
        return argon2.verify(pw, hashed)
    except ValueError:  # hash hỏng/không phải argon2
        return False


def dummy_verify(pw: str) -> None:
    """Chạy Argon2 giả để cân bằng thời gian khi tài khoản không tồn tại."""
    verify_password(pw[:MAX_PASSWORD_LEN], _DUMMY_HASH)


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
    if not key:
        return False
    expected = hmac.new(key.encode(), sp.policy.model_dump_json().encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sp.sig)


class RateLimiter:
    """Cửa sổ trượt: tối đa `limit` lần mỗi `window` giây cho mỗi khóa (thread-safe, giới hạn RAM)."""

    def __init__(self, limit: int, window: int, max_keys: int = 4096):
        self.limit, self.window, self.max_keys = limit, window, max_keys
        self.hits: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> bool:
        t = time.monotonic()
        with self._lock:
            if len(self.hits) > self.max_keys:
                stale = [k for k, q in self.hits.items() if not q or q[-1] <= t - self.window]
                for k in stale:
                    del self.hits[k]
                if len(self.hits) > self.max_keys:
                    self.hits.pop(next(iter(self.hits)))
            q = self.hits[key]
            while q and q[0] <= t - self.window:
                q.popleft()
            if len(q) >= self.limit:
                return False
            q.append(t)
            return True
