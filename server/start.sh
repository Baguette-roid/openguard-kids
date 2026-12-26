#!/usr/bin/env bash
# Chạy máy chủ OpenGuard Kids trên macOS bằng một lệnh (từ thư mục gốc): bash server/start.sh [PORT]
# Lần đầu: tạo .venv, khóa dữ liệu, chứng chỉ, CSDL và tài khoản demo. Các lần sau: giữ nguyên, chỉ khởi động.
set -euo pipefail

PORT=${1:-8443}
REPO=$(cd "$(dirname "$0")/.." && pwd)
PY="$REPO/.venv/bin/python"
KEY_FILE="$REPO/certs/data.key"

cd "$REPO"

if lsof -iTCP:"$PORT" -sTCP:LISTEN -t >/dev/null 2>&1; then
    echo "Cổng $PORT đang được dùng. Đóng tiến trình cũ hoặc chạy: bash server/start.sh <cổng khác>"
    exit 1
fi

# 1. Python 3.11+ và thư viện
if [ ! -x "$PY" ]; then
    command -v python3 >/dev/null || { echo "Chưa có python3. Cài Python 3.11+ (vd: brew install python) rồi chạy lại."; exit 1; }
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Cần Python 3.11 trở lên."; exit 1; }
    echo "Đang tạo môi trường ảo (.venv)..."
    python3 -m venv .venv
fi
if ! "$PY" -c "import sys; from importlib.util import find_spec; sys.exit(any(not find_spec(m) for m in 'fastapi uvicorn sqlalchemy alembic passlib argon2 cryptography jinja2 multipart'.split()))"; then
    echo "Đang cài thư viện (lần đầu có thể mất 1-2 phút)..."
    "$PY" -m pip install -r server/requirements.txt
fi

# 2. Khóa mã hóa: mất khóa là mất dữ liệu nên không tự tạo khóa mới khi đã có ogk.db
mkdir -p certs
if [ -z "${OGK_DATA_KEY:-}" ]; then
    if [ ! -f "$KEY_FILE" ]; then
        if [ -f ogk.db ] && [ -z "${OGK_DB_URL:-}" ]; then
            echo "Đã có ogk.db nhưng thiếu khóa. Đặt OGK_DATA_KEY bằng khóa cũ rồi chạy lại."
            exit 1
        fi
        (umask 077; "$PY" -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())" > "$KEY_FILE")
        echo "Đã tạo khóa dữ liệu: $KEY_FILE. Hãy sao lưu tệp này."
    fi
    export OGK_DATA_KEY
    OGK_DATA_KEY=$(tr -d '[:space:]' < "$KEY_FILE")
fi

# 3. Địa chỉ mạng nội bộ (macOS) và chứng chỉ
IP=$(ipconfig getifaddr en0 2>/dev/null || ipconfig getifaddr en1 2>/dev/null || true)
if [ -z "$IP" ]; then
    IP="127.0.0.1"
    echo "Cảnh báo: không lấy được IP mạng nội bộ, chỉ dùng được trên máy này."
fi
if [ ! -f certs/server.pem ] || ! "$PY" server/make_certs.py --check "$IP" >/dev/null 2>&1; then
    "$PY" server/make_certs.py "$IP"
    echo "Chứng chỉ mới cho $IP. Trình duyệt cần tin cậy certs/ca.pem."
fi
PIN=$("$PY" server/make_certs.py --pin)

# 4. CSDL và dữ liệu demo
export PYTHONPATH="$REPO:$REPO/server"
export OGK_DB_URL="${OGK_DB_URL:-sqlite:///$REPO/ogk.db}"
(cd server && "$PY" -m alembic upgrade head)
"$PY" server/seed.py

echo
echo "Phụ huynh mở:      https://${IP}:$PORT  (hoặc https://localhost:$PORT)"
echo "Tài khoản demo:    phuhuynh@demo.local / DemoPassword123"
echo "Tin cậy CA (1 lần): open certs/ca.pem  (chọn Always Trust trong Keychain nếu muốn hết cảnh báo)"
echo "Cài trên máy trẻ:  .\\agent\\install.ps1 -ServerUrl https://${IP}:$PORT -Pin \"$PIN\" -Code <mã ở trang Thiết bị>"
echo "Dừng máy chủ: Ctrl+C"
echo
exec "$PY" -m uvicorn app.main:app --host 0.0.0.0 --port "$PORT" \
    --ssl-keyfile certs/server.key --ssl-certfile certs/server.pem
