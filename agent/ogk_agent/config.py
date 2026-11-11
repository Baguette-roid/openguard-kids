import os
from pathlib import Path

DATA_DIR = Path(os.getenv("PROGRAMDATA", ".")) / "OpenGuardKids"
SERVER_URL = os.getenv("OGK_SERVER_URL", "https://127.0.0.1:8443")
PINNED_CERT_SHA256 = os.getenv("OGK_PINNED_CERT", "")
PIPE_NAME = r"\\.\pipe\ogk-agent"
