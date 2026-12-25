#!/usr/bin/env bash
# Cài hoặc nâng cấp máy chủ trên VPS Ubuntu 24.04 / Debian 12:  sudo bash server/deploy-vps.sh <IP công khai của VPS>
# Chạy lại được nhiều lần: giữ nguyên dữ liệu, khóa mã hóa và pin.
set -euo pipefail
IP=${1:?Thiếu IP công khai. Ví dụ: sudo bash server/deploy-vps.sh 203.0.113.10}
PORT=8443
REPO=$(cd "$(dirname "$0")/.." && pwd)
[ "$(id -u)" = 0 ] || { echo "Cần chạy bằng sudo."; exit 1; }
case $REPO in /root*|/home/*) echo "Hãy giải nén vào /opt/openguard-kids rồi chạy lại."; exit 1;; esac
cd "$REPO"

apt-get update -qq
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq python3-venv openssl curl >/dev/null
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || { echo "Cần Python 3.11 trở lên (Ubuntu 24.04 hoặc Debian 12)."; exit 1; }
id ogk >/dev/null 2>&1 || useradd --system --home "$REPO" --shell /usr/sbin/nologin ogk
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r server/requirements.txt

mkdir -p certs
if [ ! -f certs/ogk.env ]; then
    [ ! -f var/ogk.db ] || { echo "Đã có var/ogk.db nhưng thiếu certs/ogk.env (khóa mã hóa). Khôi phục tệp này rồi chạy lại."; exit 1; }
    (umask 077; printf 'OGK_DATA_KEY=%s\nOGK_DB_URL=sqlite:///%s/var/ogk.db\nPYTHONPATH=%s:%s/server\n' \
        "$(openssl rand -base64 32)" "$REPO" "$REPO" "$REPO" > certs/ogk.env)
fi
set -a; . certs/ogk.env; set +a
if [ ! -f certs/server.pem ] || ! .venv/bin/python server/make_certs.py --check "$IP"; then
    .venv/bin/python server/make_certs.py "$IP" >/dev/null
    echo "Chứng chỉ mới cho $IP: trình duyệt cần nhập lại certs/ca.pem."
fi
# Mã nguồn thuộc root; tài khoản dịch vụ chỉ ghi được dữ liệu của mình
chown -R root:root "$REPO"; chmod -R go-w "$REPO"
mkdir -p var; chown -R ogk:ogk var; chmod 700 var
chown root:ogk certs/server.key; chmod 640 certs/server.key; chmod 600 certs/ogk.env

# Tài khoản demo có mật khẩu ngẫu nhiên: máy chủ này ai trên Internet cũng gõ cửa được
as_ogk() { runuser -u ogk --preserve-environment -- "$@"; }
(cd server && as_ogk ../.venv/bin/python -m alembic upgrade head >/dev/null 2>&1) || { echo "Tạo CSDL thất bại."; exit 1; }
export OGK_SEED_PW; OGK_SEED_PW=$(openssl rand -hex 10)
as_ogk .venv/bin/python server/seed.py > var/seed.txt   # có token thiết bị nên không in ra màn hình
NEW=$(grep -c '^Phụ huynh:' var/seed.txt || true); rm -f var/seed.txt

cat > /etc/systemd/system/ogk-server.service <<UNIT
[Unit]
Description=OpenGuard Kids Server
After=network-online.target
Wants=network-online.target

[Service]
User=ogk
WorkingDirectory=$REPO
EnvironmentFile=$REPO/certs/ogk.env
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=$REPO/.venv/bin/python -m uvicorn app.main:app --host 0.0.0.0 --port $PORT --ssl-keyfile certs/server.key --ssl-certfile certs/server.pem
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectHome=true
ProtectSystem=strict
ReadWritePaths=$REPO/var

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable -q ogk-server
systemctl restart ogk-server
if command -v ufw >/dev/null && ufw status | grep -q '^Status: active'; then ufw allow $PORT/tcp >/dev/null; fi

for _ in $(seq 30); do curl -fsk -o /dev/null "https://127.0.0.1:$PORT/health" && OK=1 && break; sleep 1; done
[ "${OK:-}" ] || { echo "Máy chủ không lên. Xem: journalctl -u ogk-server -n 50"; exit 1; }

echo
echo "Phụ huynh mở:      https://$IP:$PORT"
echo "Cài trên máy trẻ:  .\\agent\\install.ps1 -ServerUrl https://$IP:$PORT -Pin \"$(.venv/bin/python server/make_certs.py --pin)\" -Code <mã ở trang Thiết bị>"
if [ "$NEW" != 0 ]; then
    echo "Đăng nhập:         phuhuynh@demo.local (quản trị: admin@demo.local)"
    echo "Mật khẩu:          $OGK_SEED_PW   <- chỉ hiện một lần, hãy ghi lại"
fi
echo "Sao lưu:           $REPO/certs/ogk.env và $REPO/var/ogk.db"
echo "Nhớ mở cổng $PORT/tcp trong trang quản trị của nhà cung cấp VPS nếu họ có tường lửa riêng."
