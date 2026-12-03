"""Kênh tray ↔ service: HTTP JSON trên 127.0.0.1, mỗi yêu cầu kèm header X-OGK-Token.

Token cục bộ ghi trong LOCAL_TOKEN_FILE (Users đọc được, chỉ SYSTEM/Admin ghi): mọi chương trình
chạy dưới tài khoản của trẻ đều đọc được nên token chỉ chặn trang web/máy khác gọi vào, không chống
chính người dùng máy. Các thao tác ở đây vì thế chỉ là việc trẻ vốn được làm (xin giờ, báo chặn nhầm, xem tình trạng).
"""
import hmac
import json
import secrets
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx


def new_token(path: Path) -> str:
    token = secrets.token_urlsafe(24)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(token, encoding="utf-8")
    from ogk_agent.cache import secure_token_file
    secure_token_file(path)
    return token


def serve(handle, token: str, port: int) -> ThreadingHTTPServer:
    """`handle(path, body: dict) -> dict` do service cung cấp; lỗi ném ra thành 500/502."""

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            super().setup()
            self.request.settimeout(5.0)

        def do_POST(self):
            host = (self.headers.get("Host") or "").split(":")[0].lower()
            if host and host not in ("127.0.0.1", "localhost"):
                return self._send(403, {"error": "Host không hợp lệ"})
            if not hmac.compare_digest(self.headers.get("X-OGK-Token", ""), token):
                return self._send(403, {"error": "sai token"})
            try:
                raw_len = int(self.headers.get("Content-Length") or 0)
                if raw_len < 0 or raw_len > 4096:
                    return self._send(400, {"error": "Content-Length không hợp lệ"})
                body = json.loads(self.rfile.read(raw_len) or b"{}")
                self._send(200, handle(self.path, body))
            except KeyError:
                self._send(404, {"error": "không có"})
            except httpx.HTTPError as e:
                self._send(502, {"error": f"Không gửi được tới máy chủ: {e.__class__.__name__}"})
            except Exception as e:  # dữ liệu sai từ tray
                self._send(400, {"error": str(e)[:200]})

        def _send(self, code: int, obj: dict):
            data = json.dumps(obj, ensure_ascii=False).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def log_message(self, *_a):
            pass

    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    httpd.daemon_threads = True
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def call(path: str, body: dict | None = None, *, token: str, port: int, timeout: float = 20) -> dict:
    """Phía tray gọi service."""
    r = httpx.post(f"http://127.0.0.1:{port}{path}", json=body or {}, headers={"X-OGK-Token": token},
                   timeout=timeout, trust_env=False)
    data = r.json()
    if r.status_code != 200:
        raise RuntimeError(data.get("error", str(r.status_code)))
    return data
