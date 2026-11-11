import hashlib
import hmac
import secrets

from passlib.hash import argon2

from shared.schemas import Policy, SignedPolicy


def hash_password(pw: str) -> str:
    if len(pw) < 10:
        raise ValueError("Mật khẩu tối thiểu 10 ký tự")
    return argon2.hash(pw)


def verify_password(pw: str, hashed: str) -> bool:
    return argon2.verify(pw, hashed)


def new_secret(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def new_pairing_code() -> str:
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    return "".join(secrets.choice(alphabet) for _ in range(8))


def sign_policy(policy: Policy, key: str) -> SignedPolicy:
    sig = hmac.new(key.encode(), policy.model_dump_json().encode(), hashlib.sha256).hexdigest()
    return SignedPolicy(policy=policy, sig=sig)


def verify_policy(sp: SignedPolicy, key: str) -> bool:
    expected = hmac.new(key.encode(), sp.policy.model_dump_json().encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sp.sig)
