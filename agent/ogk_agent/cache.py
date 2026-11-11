"""Bộ nhớ đệm SQLite cục bộ cho Agent (Cache):
- Lưu trữ credentials (device_id, tokens, policy_key, child_id).
- Lưu trữ policy_cache (bản SignedPolicy đã xác thực gần nhất để chạy offline).
- Hàng đợi sự kiện event_queue (hỗ trợ chống trùng idem_key và gửi theo lô).
- Lưu trữ thời gian sử dụng trong ngày used_today (cho phép phục hồi sau khi khởi động lại).
- Cơ chế wipe() xóa sạch dữ liệu phục vụ nút 'Xóa toàn bộ dữ liệu'.
- Thiết lập phân quyền bảo vệ an toàn (ACL) trên Windows / POSIX.
"""

import json
import logging
import os
from pathlib import Path
import platform
import sqlite3
import subprocess
import time
from typing import Any

from ogk_agent.config import DATA_DIR
from shared.schemas import Event, EventType, Policy, SignedPolicy

logger = logging.getLogger(__name__)


def get_default_db_path() -> Path:
    """Xác định đường dẫn DB an toàn tùy theo hệ điều hành hoặc môi trường test."""
    db_dir = DATA_DIR
    try:
        db_dir.mkdir(parents=True, exist_ok=True)
    except Exception:
        # Fallback thư mục tạm thời nếu không có quyền ghi ProgramData
        db_dir = Path("./.ogk_cache")
        db_dir.mkdir(parents=True, exist_ok=True)
    return db_dir / "agent_cache.db"


class Cache:
    """Quản trị cơ sở dữ liệu SQLite cục bộ của Agent."""

    def __init__(self, db_path: Path | str | None = None) -> None:
        if db_path is None:
            self.db_path = get_default_db_path()
        else:
            self.db_path = Path(db_path)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._init_db()
        self._apply_acl()

    def _get_connection(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        # Kích hoạt WAL mode để tối ưu hiệu năng và an toàn giao dịch
        conn.execute("PRAGMA journal_mode = WAL;")
        return conn

    def _init_db(self) -> None:
        """Tạo schema cơ sở dữ liệu nếu chưa tồn tại."""
        with self._get_connection() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS credentials (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    device_id TEXT NOT NULL,
                    access_token TEXT NOT NULL,
                    refresh_token TEXT NOT NULL,
                    policy_key TEXT NOT NULL,
                    child_id TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS policy_cache (
                    version INTEGER PRIMARY KEY,
                    child_id TEXT NOT NULL,
                    signed_json TEXT NOT NULL,
                    sig TEXT NOT NULL,
                    updated_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS event_queue (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    idem_key TEXT UNIQUE NOT NULL,
                    ts INTEGER NOT NULL,
                    device_id TEXT NOT NULL,
                    child_id TEXT NOT NULL,
                    type TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    duration_sec INTEGER NOT NULL DEFAULT 0,
                    policy_id INTEGER NOT NULL,
                    in_flight INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS used_today (
                    date TEXT PRIMARY KEY,
                    used_sec REAL NOT NULL DEFAULT 0.0,
                    group_used_json TEXT NOT NULL DEFAULT '{}',
                    updated_at REAL NOT NULL
                );
                """
            )
            conn.commit()

    def _apply_acl(self) -> None:
        """Phân quyền bảo vệ cơ sở dữ liệu chỉ cho Quản trị viên và SYSTEM truy cập."""
        try:
            if platform.system() == "Windows":
                # Dùng icacls trên Windows để chỉ cho Administrators và SYSTEM toàn quyền
                target = str(self.db_path.parent)
                cmd = f'icacls "{target}" /inheritance:r /grant:r "SYSTEM":(OI)(CI)F /grant:r "Administrators":(OI)(CI)F'
                subprocess.run(cmd, shell=True, capture_output=True, timeout=5)
            else:
                # Trên hệ điều hành Unix/macOS: quyền 0o600 cho file và 0o700 cho thư mục
                os.chmod(self.db_path.parent, 0o700)
                if self.db_path.exists():
                    os.chmod(self.db_path, 0o600)
        except Exception as e:
            logger.debug(f"Không thể áp dụng ACL chặt chẽ (có thể do môi trường test): {e}")

    # ==================== CREDENTIALS ====================

    def save_credentials(
        self,
        device_id: str,
        access_token: str,
        refresh_token: str,
        policy_key: str,
        child_id: str,
    ) -> None:
        """Lưu hoặc cập nhật thông tin đăng thực của thiết bị."""
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO credentials
                (id, device_id, access_token, refresh_token, policy_key, child_id, updated_at)
                VALUES (1, ?, ?, ?, ?, ?, ?);
                """,
                (device_id, access_token, refresh_token, policy_key, child_id, time.time()),
            )
            conn.commit()

    def get_credentials(self) -> dict[str, str] | None:
        """Lấy thông tin xác thực thiết bị."""
        with self._get_connection() as conn:
            cur = conn.execute(
                "SELECT device_id, access_token, refresh_token, policy_key, child_id FROM credentials WHERE id = 1;"
            )
            row = cur.fetchone()
            if not row:
                return None
            return {
                "device_id": row["device_id"],
                "access_token": row["access_token"],
                "refresh_token": row["refresh_token"],
                "policy_key": row["policy_key"],
                "child_id": row["child_id"],
            }

    # ==================== POLICY CACHE ====================

    def save_policy(self, sp: SignedPolicy) -> None:
        """Lưu bản chính sách có chữ ký số mới nhất vào cache."""
        policy_json = sp.policy.model_dump_json()
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO policy_cache
                (version, child_id, signed_json, sig, updated_at)
                VALUES (?, ?, ?, ?, ?);
                """,
                (sp.policy.version, sp.policy.child_id, policy_json, sp.sig, time.time()),
            )
            conn.commit()

    def get_cached_policy(self) -> SignedPolicy | None:
        """Lấy bản chính sách mới nhất (theo version cao nhất)."""
        with self._get_connection() as conn:
            cur = conn.execute(
                "SELECT signed_json, sig FROM policy_cache ORDER BY version DESC LIMIT 1;"
            )
            row = cur.fetchone()
            if not row:
                return None
            try:
                p_dict = json.loads(row["signed_json"])
                policy = Policy.model_validate(p_dict)
                return SignedPolicy(policy=policy, sig=row["sig"])
            except Exception as e:
                logger.error(f"Lỗi parse chính sách từ cache: {e}")
                return None

    # ==================== EVENT QUEUE ====================

    def enqueue_event(self, event: Event) -> None:
        """Thêm sự kiện vào hàng đợi (tự động bỏ qua nếu trùng idem_key)."""
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT INTO event_queue
                (idem_key, ts, device_id, child_id, type, subject, duration_sec, policy_id, in_flight)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
                ON CONFLICT(idem_key) DO NOTHING;
                """,
                (
                    event.idem_key,
                    event.ts,
                    event.device_id,
                    event.child_id,
                    event.type.value,
                    event.subject,
                    event.duration_sec,
                    event.policy_id,
                ),
            )
            conn.commit()

    def get_pending_events(self, batch_size: int = 500) -> list[Event]:
        """Lấy danh sách các sự kiện đang chờ gửi lên server."""
        with self._get_connection() as conn:
            cur = conn.execute(
                """
                SELECT idem_key, ts, device_id, child_id, type, subject, duration_sec, policy_id
                FROM event_queue
                ORDER BY id ASC LIMIT ?;
                """,
                (batch_size,),
            )
            events: list[Event] = []
            for row in cur.fetchall():
                try:
                    events.append(
                        Event(
                            idem_key=row["idem_key"],
                            ts=row["ts"],
                            device_id=row["device_id"],
                            child_id=row["child_id"],
                            type=EventType(row["type"]),
                            subject=row["subject"],
                            duration_sec=row["duration_sec"],
                            policy_id=row["policy_id"],
                        )
                    )
                except Exception as e:
                    logger.warning(f"Bỏ qua sự kiện lỗi schema trong cache: {e}")
            return events

    def ack_events(self, idem_keys: list[str]) -> None:
        """Xác nhận máy chủ đã nhận thành công và xóa sự kiện khỏi hàng đợi."""
        if not idem_keys:
            return
        with self._get_connection() as conn:
            placeholders = ",".join("?" for _ in idem_keys)
            conn.execute(
                f"DELETE FROM event_queue WHERE idem_key IN ({placeholders});",
                idem_keys,
            )
            conn.commit()

    # ==================== USED TODAY ====================

    def get_used_today(self, date_str: str) -> tuple[float, dict[str, float]]:
        """Lấy số giây đã dùng và nhóm ứng dụng đã dùng trong ngày date_str."""
        with self._get_connection() as conn:
            cur = conn.execute(
                "SELECT used_sec, group_used_json FROM used_today WHERE date = ?;",
                (date_str,),
            )
            row = cur.fetchone()
            if not row:
                return 0.0, {}
            try:
                g_dict = json.loads(row["group_used_json"])
                return float(row["used_sec"]), g_dict
            except Exception:
                return float(row["used_sec"]), {}

    def save_used_today(
        self,
        date_str: str,
        used_sec: float,
        group_used: dict[str, float],
    ) -> None:
        """Lưu lại thời gian đã dùng trong ngày."""
        group_json = json.dumps(group_used)
        with self._get_connection() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO used_today (date, used_sec, group_used_json, updated_at)
                VALUES (?, ?, ?, ?);
                """,
                (date_str, used_sec, group_json, time.time()),
            )
            conn.commit()

    # ==================== WIPE DATA ====================

    def wipe(self) -> None:
        """Xóa sạch toàn bộ dữ liệu trong cơ sở dữ liệu (phục vụ nút 'Xóa toàn bộ dữ liệu')."""
        with self._get_connection() as conn:
            conn.execute("DELETE FROM credentials;")
            conn.execute("DELETE FROM policy_cache;")
            conn.execute("DELETE FROM event_queue;")
            conn.execute("DELETE FROM used_today;")
            conn.commit()
            conn.execute("VACUUM;")
