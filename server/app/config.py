import os

DB_URL = os.getenv("OGK_DB_URL", "sqlite:///./ogk.db")
SECRET_KEY = os.getenv("OGK_SECRET_KEY", "dev-only-change-me")
DATA_KEY = os.getenv("OGK_DATA_KEY", "")  # 32 byte base64 cho AES-GCM
