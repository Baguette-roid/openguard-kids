# OpenGuard Kids

Công cụ đồng hành quản lý thời gian dùng máy tính của trẻ em — minh bạch với trẻ, tối thiểu dữ liệu.

## Cấu trúc

- `shared/` — schema dùng chung server và agent (hợp đồng giao tiếp, xem `docs/API_CONTRACT.md`)
- `server/` — FastAPI + SQLAlchemy + SQLite, migration Alembic trong `server/migrations/`
- `agent/` — service Windows, DNS proxy, tray UI
- `dashboard/` — template Jinja2 cho phụ huynh và màn hình trẻ
- `tests/`, `docs/`, `data/`, `demo/`

## Báo cáo và video

| Nội dung | Vị trí |
| --- | --- |
| Báo cáo chính | `docs/BaoCao.docx` |
| Báo cáo kỹ thuật mạng M1–M6 | `docs/BaoCaoKyThuatMang.pdf` |
| Video demo (5:56) | https://youtu.be/p1lNREAnmxs, bản gốc `demo/video.mp4`, phụ đề `demo/video.srt` |
| Khai báo sử dụng AI | `docs/AI_USAGE.docx` (bản rút gọn `docs/AI_USAGE.md`), báo cáo Chương 4 |
| Phân công | `docs/PHAN_CONG.md`, báo cáo Phụ lục A |

## Cần gì

- **Máy chủ:** Windows có Python 3.11 trở lên (có thể là máy của phụ huynh).
- **Máy của trẻ:** Windows 10/11 x64 có Python 3.11 trở lên, quyền Administrator lúc cài.
- **Phụ huynh xem:** trình duyệt trên bất kỳ máy hay điện thoại nào.
- Máy trẻ và máy phụ huynh phải truy cập được máy chủ. Cùng Wi-Fi/LAN thì không cần làm gì thêm; khác mạng xem "Dùng khi khác mạng".

## Chạy máy chủ (PowerShell, từ thư mục gốc)

```
powershell -ExecutionPolicy Bypass -File .\server\start.ps1
```

## Chạy máy chủ trên macOS (Terminal, từ thư mục gốc)

```bash
bash server/start.sh        # mặc định cổng 8443; đổi cổng: bash server/start.sh 9443
```

Cần Python 3.11+ (`brew install python`). Lần đầu script tự tạo `.venv`, `certs/data.key` (`chmod 600`), chứng chỉ cho IP Wi-Fi/LAN (`en0`/`en1`), chạy migration Alembic và tạo tài khoản demo. Ghi chú: Windows Service và Tray UI chỉ chạy trên Windows; trên macOS có thể chạy server, `pytest` và `PYTHONPATH=.:agent python -m ogk_agent run`.

Lần đầu, script tự tạo thư viện, khóa dữ liệu, chứng chỉ, CSDL và tài khoản demo. Sau đó nó in địa chỉ cho phụ huynh và lệnh cài cho máy trẻ. Lần sau chạy lại đúng lệnh đó.

- Chạy bằng quyền Administrator ở lần đầu để mở cổng 8443 trên tường lửa (chỉ cho máy cùng mạng con). Không có quyền thì script in ra lệnh cần chạy.
- Sao lưu `certs\data.key`: mất khóa là mất dữ liệu đã mã hóa.
- Đừng xóa `certs\server.key`: khóa mới có pin mới, máy đã ghép sẽ mất kết nối.
- Máy chủ đổi IP thì máy trẻ không tìm thấy nó nữa: đặt IP cố định trong router, hoặc dùng VPS (địa chỉ không đổi).
- Tài khoản demo có mật khẩu công khai trong README này, chỉ dùng để thử.

## Dùng khi khác mạng: cài máy chủ lên VPS

Máy của trẻ và điện thoại phụ huynh chỉ cần có Internet, không cần chung mạng. Cần một VPS Ubuntu 24.04 (hoặc Debian 12) có IP công khai; nên chọn nhà cung cấp đặt máy tại Việt Nam vì đây là dữ liệu của trẻ em.

Từ thư mục gốc trên máy Windows, thay `<IP>` bằng IP của VPS:

```
tar -czf ../may-chu.tar.gz --exclude=__pycache__ --exclude=*.db server shared dashboard data
scp ../may-chu.tar.gz root@<IP>:/tmp/
ssh root@<IP> "mkdir -p /opt/openguard-kids && tar -xzf /tmp/may-chu.tar.gz -C /opt/openguard-kids && bash /opt/openguard-kids/server/deploy-vps.sh <IP>"
scp root@<IP>:/opt/openguard-kids/certs/ca.pem .
```

- Script in ra địa chỉ, lệnh cài cho máy trẻ và **mật khẩu ngẫu nhiên, chỉ hiện một lần**. Mật khẩu demo ở README này không dùng được trên VPS.
- Nhập `ca.pem` vào máy và điện thoại của phụ huynh trước khi đăng nhập. Trên mạng lạ, đừng bấm bỏ qua cảnh báo chứng chỉ.
- Nâng cấp: chạy lại đúng các lệnh trên. Dữ liệu, khóa và pin được giữ nguyên.
- Sao lưu `certs/ogk.env` và `var/ogk.db` trên VPS: mất khóa là mất dữ liệu đã mã hóa.
- Không chuyển dữ liệu từ máy chủ LAN sang: máy trẻ phải ghép lại với VPS.

## Chạy từng bước (cho người phát triển)

```
python -m venv .venv ; .venv\Scripts\pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest

# Khóa mã hóa dữ liệu (AES-GCM). Tạo một lần, cất kỹ: mất khóa là mất dữ liệu đã mã hóa.
$env:OGK_DATA_KEY = .venv\Scripts\python -c "import os,base64;print(base64.b64encode(os.urandom(32)).decode())"
$env:PYTHONPATH = ".;server"

cd server ; ..\.venv\Scripts\alembic upgrade head ; cd ..
.venv\Scripts\python server\seed.py          # in ra token thiết bị demo
.venv\Scripts\python server\make_certs.py    # CA tự ký + cert, in pin cho agent
.venv\Scripts\uvicorn app.main:app --host 0.0.0.0 --port 8443 --ssl-keyfile certs/server.key --ssl-certfile certs/server.pem
```

Mở `https://localhost:8443` (trình duyệt sẽ cảnh báo CA tự ký; nhập `certs/ca.pem` vào kho tin cậy để hết cảnh báo).
Chạy thử không TLS: thêm `$env:OGK_COOKIE_SECURE = "0"`, bỏ hai tham số `--ssl-*`.

Tài khoản demo: phụ huynh `phuhuynh@demo.local` / `DemoPassword123`, quản trị `admin@demo.local` / `DemoPassword123`.

Có `ogk.db` cũ từ trước khi có migration? Xóa nó rồi chạy lại `alembic upgrade head`.

## Agent trên máy của trẻ

Ghép đôi: phụ huynh vào **Thiết bị** trên dashboard, tích ô đồng ý, lấy mã 8 ký tự.

Chạy thử (không cài service; DNS proxy cổng 53/80 cần PowerShell "Run as administrator", thiếu quyền thì agent chạy tiếp không lọc DNS):

```
$env:PYTHONPATH = ".;agent" ; $env:OGK_SERVER_URL = "https://127.0.0.1:8443" ; $env:OGK_PINNED_CERT = "<pin do make_certs.py in>"
.venv\Scripts\python -m ogk_agent enroll <MÃ>
.venv\Scripts\python -m ogk_agent run       # cửa sổ 1
.venv\Scripts\python -m ogk_agent tray      # cửa sổ 2: biểu tượng khay
```

`run` không đổi DNS của máy, nên báo cáo chỉ có ứng dụng, không có tên miền. Muốn thử cả tên miền: chạy cửa sổ 1 bằng quyền admin, đặt DNS như dưới, tắt "Dùng DNS bảo mật" trong trình duyệt rồi mở lại trình duyệt. Thử xong chạy dòng thứ ba, nếu không máy mất mạng khi agent tắt.

```
Set-DnsClientServerAddress -InterfaceAlias "Wi-Fi" -ServerAddresses 127.0.0.1
Set-DnsClientServerAddress -InterfaceAlias "Wi-Fi" -ServerAddresses ::1
Set-DnsClientServerAddress -InterfaceAlias "Wi-Fi" -ResetServerAddresses
```

Chuẩn bị trên máy trẻ: chép thư mục dự án sang, cài Python từ python.org (chọn "Install for all users"), rồi mở PowerShell bằng quyền Administrator ở thư mục dự án:

```
Set-ExecutionPolicy -Scope Process Bypass
$py = (Get-Command python).Source
& $py -m pip install -r agent\requirements.txt
# dán lệnh mà server\start.ps1 đã in, thêm -Python $py và mã ghép đôi
.\agent\install.ps1 -ServerUrl https://<ip>:8443 -Pin "<pin>" -Code <MÃ> -Python $py
```

Cài thật (service `OgkAgent`, tự khởi động lại khi bị kill, DNS máy trỏ về 127.0.0.1 và ::1, tray chạy khi đăng nhập):
`.\agent\install.ps1 -ServerUrl https://<ip>:8443 -Pin <pin> -Code <MÃ>`. Gỡ: `.\agent\uninstall.ps1` (hỏi email + mật khẩu của chính phụ huynh của trẻ, có ghi sự kiện lên server). Nên dùng Python cài cho mọi người dùng (không phải `.venv`) vì PythonService.exe của pywin32 cần DLL của Python.

Lưu ý:
- Tài khoản của trẻ nên là tài khoản Standard (không admin), nếu không trẻ đổi được DNS.
- `install.ps1` tắt DNS-over-HTTPS của Chrome, Edge, Firefox bằng chính sách; đóng hẳn rồi mở lại trình duyệt sau khi cài. Trình duyệt khác phải tự tắt. Chi tiết giới hạn: docstring `agent/ogk_agent/dns_proxy.py`, `docs/BaoCaoKyThuatMang.md` (M3).
- Trang bị chặn chỉ hiện lý do với `http://`; trang `https://` sẽ báo lỗi kết nối của trình duyệt (không cài CA giả), sự kiện chặn vẫn được ghi.
- Mặc định 6–11 tuổi: chặn mạng xã hội, trò chơi trực tuyến, nội dung không phù hợp; cho phép học tập, giải trí (YouTube ở chế độ hạn chế), chưa phân loại.
