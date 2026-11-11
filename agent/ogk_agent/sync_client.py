"""Client đồng bộ hóa với máy chủ OpenGuard Kids (SyncClient):
- Giao tiếp HTTP REST qua httpx (hỗ trợ offline mode và fail-open sau offline_grace_days).
- Đăng ký thiết bị (enroll) nhận TokenPair và khóa HMAC.
- Gửi định kỳ Heartbeat 60s, tự động đồng bộ clock từ server_ts.
- Tải chính sách (fetch_policy) và xác thực chữ ký HMAC-SHA256 (verify_policy).
- Đẩy sự kiện theo lô (flush_events) chống trùng lặp với idem_key.
- Hỗ trợ WebSocket khẩn cấp (commands_ws) nhận lệnh lock/unlock/add_time độ trễ < 5s.
"""

import asyncio
import hashlib
import hmac
import json
import logging
import time
from typing import Any, Callable

import httpx

from ogk_agent.cache import Cache
from ogk_agent.clock import Clock
from ogk_agent.config import SERVER_URL
from shared.schemas import (
    Command,
    CommandKind,
    EnrollRequest,
    Event,
    EventBatch,
    Heartbeat,
    HeartbeatReply,
    Policy,
    SignedPolicy,
    TokenPair,
)

logger = logging.getLogger(__name__)


class SecurityError(Exception):
    """Lỗi bảo mật khi xác thực dữ liệu từ máy chủ (chữ ký số không hợp lệ)."""

    pass


def verify_policy(sp: SignedPolicy, key: str) -> bool:
    """Xác thực chữ ký HMAC-SHA256 của chính sách bằng khóa bí mật policy_key."""
    expected = hmac.new(
        key.encode(),
        sp.policy.model_dump_json().encode(),
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, sp.sig)


class SyncClient:
    """Client giao tiếp và đồng bộ trạng thái với máy chủ trung tâm."""

    def __init__(
        self,
        server_url: str = SERVER_URL,
        device_id: str = "",
        child_id: str = "",
        access_token: str = "",
        refresh_token: str = "",
        policy_key: str = "",
        cache: Cache | None = None,
        clock: Clock | None = None,
        http_client: httpx.Client | None = None,
    ) -> None:
        self.server_url: str = server_url.rstrip("/")
        self.device_id: str = device_id
        self.child_id: str = child_id
        self.access_token: str = access_token
        self.refresh_token: str = refresh_token
        self.policy_key: str = policy_key

        self.cache: Cache | None = cache
        self.clock: Clock | None = clock
        self._custom_client: httpx.Client | None = http_client

        # Trạng thái kết nối và chạy offline
        self.last_sync_success_ts: float = time.time()
        self.is_offline: bool = False
        self.offline_grace_days: int = 7

        # Tải thông tin từ cache nếu có sẵn
        if self.cache and not self.access_token:
            creds = self.cache.get_credentials()
            if creds:
                self.device_id = creds["device_id"]
                self.access_token = creds["access_token"]
                self.refresh_token = creds["refresh_token"]
                self.policy_key = creds["policy_key"]
                self.child_id = creds["child_id"]

    def _get_http_client(self) -> httpx.Client:
        if self._custom_client is not None:
            return self._custom_client
        return httpx.Client(timeout=10.0, verify=False)

    @property
    def headers(self) -> dict[str, str]:
        hdrs = {"Content-Type": "application/json"}
        if self.access_token:
            hdrs["Authorization"] = f"Bearer {self.access_token}"
        return hdrs

    def is_fail_open_expired(self) -> bool:
        """Kiểm tra xem thời gian offline đã vượt quá thời hạn ân hạn (offline_grace_days) hay chưa.

        Nếu vượt quá, hệ thống chuyển sang chế độ fail-open (cho phép dùng để tránh ảnh hưởng việc học).
        """
        elapsed_sec = time.time() - self.last_sync_success_ts
        return elapsed_sec > (self.offline_grace_days * 86400)

    # ==================== ĐĂNG KÝ (ENROLL) ====================

    def enroll(self, code: str, hostname: str, fingerprint: str) -> TokenPair:
        """Đăng ký thiết bị với máy chủ bằng mã ghép 8 ký tự."""
        req = EnrollRequest(code=code, hostname=hostname, fingerprint=fingerprint)
        url = f"{self.server_url}/enroll"

        client = self._get_http_client()
        try:
            resp = client.post(url, json=req.model_dump())
            resp.raise_for_status()
            data = resp.json()
            token_pair = TokenPair.model_validate(data)

            self.device_id = token_pair.device_id
            self.access_token = token_pair.access_token
            self.refresh_token = token_pair.refresh_token
            self.policy_key = token_pair.policy_key

            if self.cache:
                self.cache.save_credentials(
                    device_id=self.device_id,
                    access_token=self.access_token,
                    refresh_token=self.refresh_token,
                    policy_key=self.policy_key,
                    child_id=self.child_id,
                )

            self.last_sync_success_ts = time.time()
            self.is_offline = False
            return token_pair
        except Exception as e:
            self.is_offline = True
            logger.error(f"Lỗi đăng ký thiết bị: {e}")
            raise

    # ==================== HEARTBEAT ====================

    def heartbeat(
        self,
        used_sec: int,
        locked: bool,
        policy_version: int,
    ) -> HeartbeatReply:
        """Gửi nhịp tim định kỳ tới máy chủ (mỗi 60s)."""
        now_ts = int(self.clock.trusted_now() if self.clock else time.time())
        hb = Heartbeat(
            device_id=self.device_id,
            agent_ts=now_ts,
            used_sec=used_sec,
            policy_version=policy_version,
            locked=locked,
        )
        url = f"{self.server_url}/heartbeat"
        client = self._get_http_client()

        try:
            resp = client.post(url, json=hb.model_dump(), headers=self.headers)
            resp.raise_for_status()
            reply = HeartbeatReply.model_validate(resp.json())

            self.last_sync_success_ts = time.time()
            self.is_offline = False

            # Đồng bộ clock nếu server trả về mốc thời gian chuẩn
            if self.clock and reply.server_ts:
                self.clock.sync_server(reply.server_ts)

            # Cập nhật policy nếu server có phiên bản mới hơn
            if reply.policy_version > policy_version:
                try:
                    self.fetch_policy()
                except Exception as pe:
                    logger.warning(f"Không thể cập nhật chính sách mới: {pe}")

            return reply

        except Exception as e:
            self.is_offline = True
            logger.warning(f"Lỗi gửi Heartbeat tới server: {e}")
            # Trả về reply rỗng khi offline
            return HeartbeatReply(server_ts=0, policy_version=policy_version, commands=[])

    # ==================== POLICY ====================

    def fetch_policy(self) -> SignedPolicy:
        """Tải bản chính sách mới từ máy chủ và xác thực chữ ký HMAC-SHA256."""
        url = f"{self.server_url}/policy"
        client = self._get_http_client()

        try:
            resp = client.get(url, headers=self.headers)
            resp.raise_for_status()
            data = resp.json()
            sp = SignedPolicy.model_validate(data)

            # Xác thực chữ ký
            if not self.policy_key or not verify_policy(sp, self.policy_key):
                raise SecurityError(
                    f"Chữ ký chính sách số không hợp lệ (policy v{sp.policy.version})! Giữ nguyên chính sách cũ."
                )

            # Chữ ký hợp lệ -> lưu vào cache
            if self.cache:
                self.cache.save_policy(sp)

            self.offline_grace_days = sp.policy.offline_grace_days
            self.child_id = sp.policy.child_id
            self.last_sync_success_ts = time.time()
            self.is_offline = False

            return sp

        except SecurityError:
            raise
        except Exception as e:
            self.is_offline = True
            logger.error(f"Lỗi tải chính sách từ server: {e}")
            raise

    # ==================== FLUSH EVENTS ====================

    def flush_events(self, batch_size: int = 500) -> int:
        """Đẩy các sự kiện đang chờ trong hàng đợi lên máy chủ."""
        if not self.cache:
            return 0

        pending = self.cache.get_pending_events(batch_size=batch_size)
        if not pending:
            return 0

        batch = EventBatch(events=pending)
        url = f"{self.server_url}/events"
        client = self._get_http_client()

        try:
            resp = client.post(url, json=batch.model_dump(), headers=self.headers)
            resp.raise_for_status()

            # Thành công -> xóa sự kiện đã gửi khỏi SQLite cache
            keys = [e.idem_key for e in pending]
            self.cache.ack_events(keys)

            self.last_sync_success_ts = time.time()
            self.is_offline = False
            return len(pending)

        except Exception as e:
            self.is_offline = True
            logger.warning(f"Lỗi flush {len(pending)} sự kiện lên server: {e}")
            return 0

    # ==================== WEBSOCKET KHẨN CẤP ====================

    async def listen_commands_ws(
        self,
        on_command_callback: Callable[[Command], Any],
        ws_url: str | None = None,
    ) -> None:
        """Lắng nghe lệnh khẩn cấp thời gian thực qua WebSocket (độ trễ < 5 giây)."""
        import websockets

        if ws_url is None:
            # Chuyển http(s) sang ws(s)
            base = self.server_url.replace("https://", "wss://").replace("http://", "ws://")
            ws_url = f"{base}/commands/ws?token={self.access_token}"

        while True:
            try:
                async with websockets.connect(ws_url, ping_interval=20, ping_timeout=10) as ws:
                    logger.info("Đã kết nối WebSocket lệnh khẩn với máy chủ.")
                    self.is_offline = False

                    async for message in ws:
                        try:
                            data = json.loads(message)
                            cmd = Command.model_validate(data)
                            logger.info(f"Nhận lệnh khẩn cấp qua WS: {cmd.kind.value} (id={cmd.id})")
                            res = on_command_callback(cmd)
                            if asyncio.iscoroutine(res):
                                await res
                        except Exception as parse_err:
                            logger.error(f"Lỗi xử lý lệnh WS: {parse_err}")

            except (asyncio.CancelledError, KeyboardInterrupt):
                break
            except Exception as e:
                logger.debug(f"Mất kết nối WebSocket, thử lại sau 5s: {e}")
                await asyncio.sleep(5.0)
