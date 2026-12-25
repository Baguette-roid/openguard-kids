"""Đồng bộ với server: ghép đôi, heartbeat 60 giây, tải + kiểm chữ ký chính sách, đẩy lô sự kiện,
nhận lệnh khẩn (WebSocket + heartbeat dự phòng), ghim chứng chỉ, chạy offline từ bộ đệm.

Fail-open (nhóm đã chốt): quá `offline_grace_days` không đồng bộ được thì service bỏ khóa theo giờ/lịch,
vẫn lọc DNS và chặn app bằng chính sách trong bộ đệm.
"""
import base64
import hashlib
import hmac
import json
import platform
import ssl
import threading
import time
import uuid

import httpx

from ogk_agent.config import PINNED_CERT_SHA256, SERVER_URL
from shared.schemas import (ChildRequestIn, Command, CommandKind, EnrollRequest, EventBatch, Heartbeat,
                            HeartbeatReply, Policy, SignedPolicy, TokenPair)

NET_ERRORS = (httpx.TransportError, ssl.SSLError, OSError)


def spki_pin(der_cert: bytes) -> str:
    """SHA-256 (base64) của khóa công khai trong chứng chỉ, cùng định dạng server/make_certs.py in ra."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization
    spki = x509.load_der_x509_certificate(der_cert).public_key().public_bytes(
        serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return base64.b64encode(hashlib.sha256(spki).digest()).decode()


class PinnedContext(ssl.SSLContext):
    """Kiểm pin ngay sau bắt tay TLS, trước khi gửi byte nào của yêu cầu (token không lộ cho máy giả)."""
    pin = ""

    def wrap_socket(self, sock, *args, **kwargs):
        kwargs["do_handshake_on_connect"] = True  # websockets truyền False; ép bắt tay để kiểm pin trước
        s = super().wrap_socket(sock, *args, **kwargs)
        der = s.getpeercert(binary_form=True)
        if not der:
            s.close()
            raise ssl.SSLError("Không nhận được chứng chỉ từ máy chủ")
        try:
            from datetime import datetime, timezone
            from cryptography import x509

            cert = x509.load_der_x509_certificate(der)
            now_utc = datetime.now(timezone.utc)
            if now_utc < cert.not_valid_before_utc or now_utc > cert.not_valid_after_utc:
                s.close()
                raise ssl.SSLError("Chứng chỉ máy chủ chưa có hiệu lực hoặc đã hết hạn")
            pin_val = spki_pin(der)
        except ssl.SSLError:
            raise
        except Exception as e:
            s.close()
            raise ssl.SSLError(f"Chứng chỉ máy chủ không hợp lệ: {e}") from e
        if not hmac.compare_digest(pin_val, self.pin):
            s.close()
            raise ssl.SSLError("Chứng chỉ máy chủ không khớp pin")
        return s

    def wrap_bio(self, *args, **kwargs):
        raise ssl.SSLError("BIO mode không được hỗ trợ khi bật certificate pinning")


def pinned_context(pin: str) -> PinnedContext:
    ctx = PinnedContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE  # tin bằng pin, không qua CA
    ctx.pin = pin
    return ctx


def ssl_for(pin: str = PINNED_CERT_SHA256):
    # Chưa cấu hình pin thì dùng xác thực CA thông thường của hệ thống.
    return pinned_context(pin) if pin else True


def verify_policy(sp: SignedPolicy, key: str) -> bool:
    """Giống server/app/security.py: HMAC-SHA256(policy_key, policy.model_dump_json())."""
    if not key:
        return False
    expected = hmac.new(key.encode(), sp.policy.model_dump_json().encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, sp.sig)


class SyncClient:
    """`cache` có giao diện của ogk_agent.cache.Cache. `http` thay được bằng TestClient/MockTransport khi test."""

    def __init__(self, cache, http: httpx.Client | None = None, server_url: str = SERVER_URL,
                 pin: str = PINNED_CERT_SHA256):
        self.cache, self.server_url, self.pin = cache, server_url.rstrip("/"), pin
        self.http = http or httpx.Client(base_url=self.server_url, verify=ssl_for(pin), timeout=15)
        sp = cache.load_policy()
        self.policy: Policy | None = (
            sp.policy if sp and verify_policy(sp, cache.get("policy_key", "")) else None
        )
        self._done = set(json.loads(cache.get("done_cmds", "[]")))
        self._lock = threading.Lock()  # heartbeat và WebSocket cùng ghi danh sách lệnh đã xử lý
        self._refresh_lock = threading.Lock()

    # ---- trạng thái ----
    @property
    def device_id(self) -> str | None:
        return self.cache.get("device_id")

    @property
    def child_id(self) -> str | None:
        return self.cache.get("child_id")

    @property
    def enrolled(self) -> bool:
        return bool(self.cache.get("refresh"))

    def offline_expired(self, now: float | None = None) -> bool:
        """True khi quá offline_grace_days kể từ lần đồng bộ thành công cuối -> fail-open."""
        last = float(self.cache.get("last_sync_ts", "0") or 0)
        grace = (self.policy.offline_grace_days if self.policy else 7) * 86400
        return bool(last) and (now or time.time()) - last > grace

    def _save_tokens(self, tp: TokenPair) -> None:
        for k, v in (("token", tp.access_token), ("refresh", tp.refresh_token),
                     ("policy_key", tp.policy_key), ("device_id", tp.device_id)):
            self.cache.set(k, v)

    # ---- HTTP ----
    def _call(self, method: str, path: str, **kw) -> httpx.Response:
        """Gọi kèm access token; 401 thì xoay token bằng /enroll/refresh rồi thử lại một lần."""
        r = self.http.request(method, path, headers={"Authorization": f"Bearer {self.cache.get('token', '')}"}, **kw)
        if r.status_code == 401 and self.refresh():
            r = self.http.request(method, path, headers={"Authorization": f"Bearer {self.cache.get('token')}"}, **kw)
        r.raise_for_status()
        return r

    def enroll(self, code: str) -> None:
        req = EnrollRequest(code=code, fingerprint=uuid.UUID(int=uuid.getnode()).hex, hostname=platform.node())
        r = self.http.post("/enroll", json=req.model_dump())
        r.raise_for_status()
        self._save_tokens(TokenPair.model_validate(r.json()))
        self.fetch_policy()

    def refresh(self) -> bool:
        with self._refresh_lock:
            current_refresh = self.cache.get("refresh", "")
            if not current_refresh:
                return False
            r = self.http.post("/enroll/refresh", json={"refresh_token": current_refresh})
            if r.status_code != 200:
                return False  # thiết bị đã bị gỡ: giữ chính sách cũ, phụ huynh cần ghép đôi lại
            self._save_tokens(TokenPair.model_validate(r.json()))
            return True

    def fetch_policy(self) -> bool:
        """Tải chính sách; chữ ký sai hoặc phiên bản tụt lùi thì từ chối và giữ bản cũ."""
        sp = SignedPolicy.model_validate(self._call("GET", "/policy").json())
        if not verify_policy(sp, self.cache.get("policy_key", "")):
            return False
        if self.policy is not None and sp.policy.version < self.policy.version:
            return False  # chống hạ cấp (rollback) về chính sách cũ
        if self.child_id and sp.policy.child_id != self.child_id:
            return False
        self.cache.save_policy(sp)
        self.cache.set("child_id", sp.policy.child_id)
        self.policy = sp.policy
        return True

    def heartbeat(self, used_sec: int, locked: bool, now: float | None = None, bonus_sec: int = 0,
                  open_sec: int = 0) -> HeartbeatReply:
        hb = Heartbeat(device_id=self.device_id, agent_ts=int(now or time.time()), used_sec=used_sec,
                       bonus_sec=min(bonus_sec, 86400), open_sec=min(open_sec, 86400),
                       policy_version=self.policy.version if self.policy else -1, locked=locked)
        reply = HeartbeatReply.model_validate(self._call("POST", "/heartbeat", json=hb.model_dump()).json())
        if self.policy is None or reply.policy_version > self.policy.version:
            self.fetch_policy()
        return reply

    def push_events(self) -> int:
        """Đẩy hàng đợi theo lô ≤ 500; chỉ ack khi server trả 200. Trả số sự kiện đã ack."""
        n = 0
        while batch := self.cache.pending(500):
            self._call("POST", "/events", json=EventBatch(events=batch).model_dump(mode="json"))
            self.cache.ack([e.idem_key for e in batch])
            n += len(batch)
        return n

    def sync(self, used_sec: int, locked: bool, now: float | None = None,
             bonus_sec: int = 0, open_sec: int = 0) -> tuple[HeartbeatReply | None, list[Command]]:
        """Một vòng 60 giây. Mất mạng thì trả (None, []) và chạy tiếp bằng bộ đệm."""
        if not self.enrolled:
            return None, []
        try:
            reply = self.heartbeat(used_sec, locked, now=now, bonus_sec=bonus_sec, open_sec=open_sec)
            self.push_events()
        except (httpx.HTTPStatusError, *NET_ERRORS):
            return None, []
        self.cache.set("last_sync_ts", str(int(now or time.time())))
        return reply, [c for c in reply.commands if self.accept(c)]

    def accept(self, cmd: Command) -> bool:
        """Bỏ qua lệnh đã xử lý (WS và heartbeat có thể cùng mang một lệnh). Tự xử lý `wipe`."""
        with self._lock:
            if cmd.id in self._done:
                return False
            self._done.add(cmd.id)
            self.cache.set("done_cmds", json.dumps(sorted(self._done)[-200:]))
        if cmd.kind == CommandKind.wipe:
            self.cache.wipe()
        return True

    def send_request(self, kind: str, subject: str = "", note: str = "") -> dict:
        body = ChildRequestIn(kind=kind, subject=subject, note=note)
        return self._call("POST", "/requests", json=body.model_dump(mode="json")).json()

    def child_link(self) -> str:
        return self.server_url + self._call("POST", "/auth/child-link").json()["url"]

    def parent_login_ok(self, email: str, password: str) -> bool:
        """Gỡ cài đặt hợp pháp: mật khẩu đúng (/auth/login trả 303) VÀ là phụ huynh của trẻ gắn với máy này
        (/reports/{child_id} trả 404 cho con của người khác)."""
        r = self.http.post("/auth/login", data={"email": email, "password": password}, follow_redirects=False)
        if r.status_code != 303 or self.policy is None:
            return False
        return self.http.get(f"/reports/{self.policy.child_id}").status_code == 200

    # ---- WebSocket ----
    def ws_loop(self, on_command, stop: threading.Event) -> None:
        """Chạy trong luồng riêng: nhận lệnh < 5 giây. Đứt kết nối thì thử lại sau 10 giây."""
        from websockets.sync.client import connect
        url = "ws" + self.server_url.removeprefix("http") + "/commands/ws"
        while not stop.is_set():
            try:
                with connect(url, additional_headers={"Authorization": f"Bearer {self.cache.get('token', '')}"},
                             ssl=ssl_for(self.pin) if url.startswith("wss") and self.pin else None,
                             open_timeout=10) as ws:
                    while not stop.is_set():
                        try:
                            self.on_ws_message(ws.recv(timeout=30), on_command)
                        except TimeoutError:
                            ws.send("ping")
            except Exception:  # mạng/token hết hạn (4401): heartbeat sẽ refresh, lệnh vẫn đi theo heartbeat
                stop.wait(10)

    def on_ws_message(self, text: str, on_command) -> None:
        cmd = Command.model_validate_json(text)
        if self.accept(cmd):
            on_command(cmd)
