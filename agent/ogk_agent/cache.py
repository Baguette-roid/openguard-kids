"""SQLite cục bộ trong ProgramData: chính sách ký gần nhất, hàng đợi sự kiện, kv (token, bộ đếm...)."""

import base64
import ctypes
import os
import sqlite3
import subprocess
import threading
from pathlib import Path

from shared.schemas import Event, SignedPolicy

SCHEMA = """
CREATE TABLE IF NOT EXISTS policy_cache (id INTEGER PRIMARY KEY CHECK (id = 1), json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS event_queue (idem_key TEXT PRIMARY KEY, json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS kv (k TEXT PRIMARY KEY, v TEXT NOT NULL);
"""
WIPED_KEYS = ("used_day", "used_sec", "bonus_sec", "group_used", "forced")
SENSITIVE_KEYS = frozenset({"token", "refresh", "policy_key"})


def _dpapi_protect(text: str) -> str:
    if os.name != "nt":
        return text
    try:
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        raw = text.encode("utf-8")
        buf = ctypes.create_string_buffer(raw, len(raw))
        in_blob = DATA_BLOB(len(raw), buf)
        out_blob = DATA_BLOB()
        # CRYPTPROTECT_LOCAL_MACHINE = 0x4 (SYSTEM và dịch vụ máy đọc được, không phụ thuộc user profile)
        if ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(in_blob), None, None, None, None, 0x4, ctypes.byref(out_blob)
        ):
            try:
                enc = ctypes.string_at(out_blob.pbData, out_blob.cbData)
                return "dpapi:" + base64.b64encode(enc).decode("ascii")
            finally:
                ctypes.windll.kernel32.LocalFree(out_blob.pbData)
    except Exception:
        pass
    return text


def _dpapi_unprotect(text: str) -> str:
    if not text.startswith("dpapi:") or os.name != "nt":
        return text
    try:
        from ctypes import wintypes

        class DATA_BLOB(ctypes.Structure):
            _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

        raw = base64.b64decode(text[6:])
        buf = ctypes.create_string_buffer(raw, len(raw))
        in_blob = DATA_BLOB(len(raw), buf)
        out_blob = DATA_BLOB()
        if ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(in_blob), None, None, None, None, 0, ctypes.byref(out_blob)
        ):
            try:
                return ctypes.string_at(out_blob.pbData, out_blob.cbData).decode("utf-8")
            finally:
                ctypes.windll.kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return ""
    return text


class Cache:
    def __init__(self, path: Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Dùng chung giữa các luồng (DNS, đồng bộ, đếm giờ) nên khóa bằng một Lock.
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
        if os.name != "nt":
            try:
                os.chmod(path, 0o600)
            except OSError:
                pass
        self._lock = threading.Lock()
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    def _run(self, sql: str, args=()):
        with self._lock:
            return self._db.execute(sql, args).fetchall()

    def save_policy(self, sp: SignedPolicy) -> None:
        self._run("INSERT OR REPLACE INTO policy_cache VALUES (1, ?)", (sp.model_dump_json(),))

    def load_policy(self) -> SignedPolicy | None:
        rows = self._run("SELECT json FROM policy_cache WHERE id = 1")
        return SignedPolicy.model_validate_json(rows[0][0]) if rows else None

    def enqueue(self, ev: Event) -> None:
        self._run("INSERT OR IGNORE INTO event_queue VALUES (?, ?)", (ev.idem_key, ev.model_dump_json()))

    def pending(self, limit: int = 500) -> list[Event]:
        rows = self._run("SELECT json FROM event_queue ORDER BY rowid LIMIT ?", (limit,))
        return [Event.model_validate_json(r[0]) for r in rows]

    def ack(self, idem_keys: list[str]) -> None:
        with self._lock, self._db:
            self._db.executemany("DELETE FROM event_queue WHERE idem_key = ?", [(k,) for k in idem_keys])

    def get(self, key: str, default=None) -> str | None:
        rows = self._run("SELECT v FROM kv WHERE k = ?", (key,))
        if not rows:
            return default
        val = rows[0][0]
        return _dpapi_unprotect(val) if key in SENSITIVE_KEYS else val

    def set(self, key: str, value: str) -> None:
        v = _dpapi_protect(str(value)) if key in SENSITIVE_KEYS else str(value)
        self._run("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, v))

    def wipe(self) -> None:
        """'Xóa toàn bộ dữ liệu của con tôi': xóa hàng đợi sự kiện và bộ đếm; giữ chính sách và token."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM event_queue")
            self._db.execute(f"DELETE FROM kv WHERE k IN ({','.join('?' * len(WIPED_KEYS))})", WIPED_KEYS)

    def close(self) -> None:
        self._db.close()


def _icacls_exe() -> str:
    return str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "icacls.exe")


def secure_dir(path: Path) -> None:
    """ACL: chỉ SYSTEM + Administrators toàn quyền (Users KHÔNG đọc được cache.db/token bí mật)."""
    if os.name != "nt":
        try:
            # POSIX/macOS: cho phép đi qua thư mục để đọc localapi.token (0644), không liệt kê; cache.db giữ 0600.
            os.chmod(path, 0o711)
        except OSError:
            pass
        return
    if not ctypes.windll.shell32.IsUserAnAdmin():
        return  # không phải admin: đặt ACL có thể khóa chính người dùng hiện tại khỏi thư mục của họ
    icacls = _icacls_exe()
    # Đặt owner về Administrators trước để chống standard user giữ quyền WRITE_DAC nếu tạo thư mục trước.
    grants = ["*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F"]
    try:
        subprocess.run([icacls, str(path), "/setowner", "*S-1-5-32-544"], capture_output=True, check=False)
        subprocess.run([icacls, str(path), "/inheritance:r", *sum((["/grant:r", g] for g in grants), [])],
                       capture_output=True, check=False)
    except OSError:
        pass


def secure_token_file(path: Path) -> None:
    """Cho phép Users đọc duy nhất tệp token IPC cục bộ mà không mở quyền đọc DATA_DIR/cache.db."""
    if os.name != "nt":
        try:
            os.chmod(path, 0o644)
        except OSError:
            pass
        return
    if not ctypes.windll.shell32.IsUserAnAdmin():
        return
    try:
        subprocess.run([_icacls_exe(), str(path), "/inheritance:r",
                        "/grant:r", "*S-1-5-18:F",
                        "/grant:r", "*S-1-5-32-544:F",
                        "/grant:r", "*S-1-5-32-545:R"],
                       capture_output=True, check=False)
    except OSError:
        pass
