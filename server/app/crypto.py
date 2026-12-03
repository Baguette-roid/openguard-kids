"""AES-GCM cho trường nhạy cảm (F5). Khóa chỉ lấy từ biến môi trường OGK_DATA_KEY, không hardcode."""
import base64
import binascii
from functools import lru_cache
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.types import Text, TypeDecorator

from . import config

KEY_HELP = ("Đặt biến môi trường OGK_DATA_KEY (32 byte base64), tạo bằng: "
            "python -c \"import os,base64;print(base64.b64encode(os.urandom(32)).decode())\"")


@lru_cache(maxsize=4)
def _aes_for_key(data_key: str) -> AESGCM:
    try:
        key = base64.b64decode(data_key, validate=True)
    except (binascii.Error, ValueError):
        key = b""
    if len(key) != 32:
        raise RuntimeError(KEY_HELP)
    return AESGCM(key)


def aes() -> AESGCM:
    return _aes_for_key(config.DATA_KEY)


def encrypt(text: str) -> str:
    nonce = os.urandom(12)
    return base64.b64encode(nonce + aes().encrypt(nonce, text.encode(), None)).decode()


def decrypt(blob: str) -> str:
    try:
        raw = base64.b64decode(blob, validate=True)
        if len(raw) < 28:  # 12-byte nonce + >=16-byte GCM tag
            raise ValueError("Ciphertext quá ngắn")
        return aes().decrypt(raw[:12], raw[12:], None).decode()
    except (binascii.Error, InvalidTag, UnicodeDecodeError, ValueError) as e:
        raise ValueError("Dữ liệu mã hóa không hợp lệ hoặc sai khóa") from e


class Encrypted(TypeDecorator):
    """Cột lưu chuỗi đã mã hóa; đọc ra là chuỗi gốc. Không lọc/sắp xếp được theo cột này."""
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return None if value is None else encrypt(value)

    def process_result_value(self, value, dialect):
        return None if value is None else decrypt(value)
