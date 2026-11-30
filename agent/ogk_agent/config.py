import os
from pathlib import Path

DATA_DIR = Path(os.getenv("OGK_DATA_DIR") or Path(os.getenv("PROGRAMDATA", ".")) / "OpenGuardKids")
SERVER_URL = os.getenv("OGK_SERVER_URL", "https://127.0.0.1:8443")
PINNED_CERT_SHA256 = os.getenv("OGK_PINNED_CERT", "")  # SPKI sha256 base64, do server/make_certs.py in ra
PIPE_NAME = r"\\.\pipe\ogk-agent"  # shortcut: chưa dùng; kênh tray ↔ service hiện là HTTP 127.0.0.1 (localapi)
LOCAL_API_PORT = int(os.getenv("OGK_LOCAL_PORT", "47653"))
LOCAL_TOKEN_FILE = DATA_DIR / "localapi.token"  # Users đọc được (ACL của secure_dir), chỉ SYSTEM/Admin ghi
