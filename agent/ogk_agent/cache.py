"""SQLite cục bộ trong ProgramData: chính sách ký gần nhất, hàng đợi sự kiện, kv (token, bộ đếm...)."""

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
WIPED_KEYS = ("used_day", "used_sec")


class Cache:
    def __init__(self, path: Path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # Dùng chung giữa các luồng (DNS, đồng bộ, đếm giờ) nên khóa bằng một Lock.
        self._db = sqlite3.connect(str(path), check_same_thread=False, isolation_level=None)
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
        return rows[0][0] if rows else default

    def set(self, key: str, value: str) -> None:
        self._run("INSERT OR REPLACE INTO kv VALUES (?, ?)", (key, str(value)))

    def wipe(self) -> None:
        """'Xóa toàn bộ dữ liệu của con tôi': xóa hàng đợi sự kiện và bộ đếm; giữ chính sách và token."""
        with self._lock, self._db:
            self._db.execute("DELETE FROM event_queue")
            self._db.execute(f"DELETE FROM kv WHERE k IN ({','.join('?' * len(WIPED_KEYS))})", WIPED_KEYS)

    def close(self) -> None:
        self._db.close()


def secure_dir(path: Path) -> None:
    """ACL: SYSTEM + Administrators toàn quyền, Users chỉ đọc. Không phải Windows/admin thì bỏ qua."""
    if os.name != "nt" or not ctypes.windll.shell32.IsUserAnAdmin():
        return  # không phải admin: đặt ACL có thể khóa chính người dùng hiện tại khỏi thư mục của họ
    # Dùng SID thay vì tên nhóm để chạy đúng trên Windows tiếng Việt/ngôn ngữ khác.
    grants = ["*S-1-5-18:(OI)(CI)F", "*S-1-5-32-544:(OI)(CI)F", "*S-1-5-32-545:(OI)(CI)RX"]
    try:
        subprocess.run(["icacls", str(path), "/inheritance:r", *sum((["/grant:r", g] for g in grants), [])],
                       capture_output=True, check=False)
    except OSError:
        pass
