# Báo cáo kỹ thuật mạng (phụ lục M1–M6) — OpenGuard Kids

Mục chưa thử được ghi rõ "Chưa thử". Bản nộp xuất ra `docs/BaoCaoKyThuatMang.pdf`. M5 và M6 ở `docs/FAILOVER.md`.

Môi trường đo M4 (27–28/12/2026): Windows 11 bản 10.0.26300, AMD Ryzen 7 7435HS, RAM 24 GB; máy chủ và agent chạy chung một máy (127.0.0.1:8443), agent chạy bằng lệnh `run`; mạng Wi-Fi, upstream 1.1.1.1; mã nguồn commit ac59505. Phép thử vượt rào (M3) lấy từ video demo, tài khoản trẻ là Standard user.

## M1. Sơ đồ luồng gói tin khi trẻ mở một trang bị chặn

```
 Trình duyệt          Stub resolver (Dnscache)     DNS proxy agent 127.0.0.1:53        Upstream (vd 1.1.1.1)
     |  gethostbyname      |                               |                                   |
     |-------------------->|  UDP 53: A? <miền>            |                                   |
     |                     |------------------------------>|  decide_for(qname, policy)        |
     |                     |                               |  (miễn chặn > allowed > blocked   |
     |                     |                               |   > DoH > danh mục)               |
     |                     |    [cho phép] -------------------- chuyển tiếp ------------------>|
     |                     |<------------------------------ A thật -----------------------------|
     |                     |    [chặn]  A = 127.0.0.1, TTL 60 + sự kiện blocked_domain(subject = miền cấp hai)
     |<--------------------|                               |
     | HTTP GET / tới 127.0.0.1:80 (BlockPage)             |
     |---------------------------------------------------->|  302 → {SERVER_URL}/blocked?subject=<miền cấp hai>
     | trang "Vì sao trang này bị chặn" (lý do + ai đặt luật, nút "Em nghĩ trang này bị chặn nhầm")
```

Mã tương ứng: `agent/ogk_agent/dns_proxy.py` (`DnsProxy.resolve`, `BlockPage`), `agent/ogk_agent/dns_filter.py` (`decide_for`, `second_level`), trang `server/app/routers/pages.py` → `/blocked`.
Giới hạn HTTPS: với `https://` trình duyệt báo lỗi chứng chỉ (không cài CA giả để nghe lén — cố ý); sự kiện `blocked_domain` vẫn được ghi để giải thích trên dashboard (xem docstring `dns_proxy.py`).

Cách chụp Wireshark:
1. Cài Wireshark + Npcap, chọn card **Adapter for loopback traffic capture** (vì proxy ở 127.0.0.1).
2. Bộ lọc hiển thị: `dns && ip.addr == 127.0.0.1 || (tcp.port == 80 && ip.addr == 127.0.0.1)`.
3. `ipconfig /flushdns`, mở `http://<miền mô phỏng bị chặn, vd inappropriate-test.example>` và một miền được phép (`example.com`).
4. Chụp: (a) truy vấn A + phản hồi `127.0.0.1` của miền bị chặn; (b) truy vấn được phép có phản hồi IP thật; (c) HTTP 302 từ BlockPage. Card mạng thật: lọc `dns` để thấy agent chuyển tiếp lên upstream.

| Mã | Nội dung | Vị trí trong ảnh |
| --- | --- | --- |
| M1-a | Truy vấn + phản hồi miền bị chặn | Gói 1–2 |
| M1-b | Truy vấn được phép, chuyển tiếp upstream | Gói 13–16 |
| M1-c | HTTP 302 tới trang lý do | Gói 6 và 8 |

![Bắt gói Wireshark ngày 28/12/2026, bộ lọc dns \|\| http](img/m1-wireshark.png)

Ảnh chụp ngày 28/12/2026 trên máy thử, ghép gói từ card loopback và card Wi-Fi, chỉ giữ tên miền demo. Ô dưới bên phải là nội dung gói 8: `Location: https://127.0.0.1:8443/blocked?subject=trochoi.example`.

## M2. So sánh phương án chặn

| Tiêu chí | Tệp hosts | DNS proxy cục bộ (**chọn**) | Proxy HTTP(S) | Bộ lọc WFP |
| --- | --- | --- | --- | --- |
| Độ chính xác | Thấp: chỉ khớp đúng tên, không wildcard, không danh mục | Trung bình: theo tên miền + hậu tố + danh mục; không phân biệt đường dẫn | Cao: theo URL/đường dẫn (khi giải mã TLS) | Thấp–TB: theo IP/cổng; một IP chứa nhiều trang (CDN) |
| Chặn HTTPS | Có (ở mức tên), trình duyệt báo lỗi kết nối | Có (ở mức tên); trang lý do chỉ hiện cho http:// | Chỉ khi cài CA gốc để giải mã — xâm phạm riêng tư, trái NT2 | Có (chặn kết nối), không hiện được lý do |
| Chi phí hiện thực | Rất thấp | Thấp–TB (dnslib, ~200 dòng) | Cao (TLS, chứng chỉ, tương thích ứng dụng) | Rất cao (driver/C, ký số) |
| Khả năng bị vượt | Dễ: DNS ngoài, DoH, sửa hosts nếu admin | TB: đổi DNS (cần admin), DoH/DoT, VPN | TB: bỏ cấu hình proxy, VPN, app không theo proxy | Khó nhất (mức nhân), trừ boot USB/Safe Mode |
| Ảnh hưởng hiệu năng | Không đáng kể | Nhỏ: + vài ms mỗi truy vấn chưa cache (xem M4) | Lớn: mọi byte qua proxy, giải mã TLS | Nhỏ nhưng lỗi driver có thể làm treo máy |

Vì sao chọn DNS proxy: đủ chính xác cho bộ 60 miền của đề, chặn được cả HTTPS ở mức tên mà **không** giải mã nội dung (đúng NT2 — chỉ thấy tên miền), hiện được lý do chặn (NT4), hiện thực được bằng Python thuần trong thời gian đồ án. Điểm yếu (DoH, đổi DNS) được giảm bằng tài khoản Standard + chính sách trình duyệt (M3).

## M3. Phân tích đường vòng (≥ 7 kỹ thuật)

Thử trên tài khoản trẻ (Standard user) trừ khi ghi khác.

| # | Kỹ thuật | Mô tả | Kết quả thử thực tế | Biện pháp đối phó / lý do chấp nhận | Rủi ro còn lại |
| --- | --- | --- | --- | --- | --- |
| 1 | Đổi DNS thủ công (8.8.8.8) | Sửa DNS card mạng để bỏ qua 127.0.0.1 | Chưa thử | Standard user không có quyền đổi DNS card mạng; chưa chuyển hướng cổng 53 (xem docstring `dns_proxy.py`) | Trẻ có quyền admin |
| 2 | DNS-over-HTTPS trong trình duyệt | Bật "Secure DNS" Chrome/Edge/Firefox | `dns.google` trả NXDOMAIN (27/12/2026); chưa thử bật Secure DNS từng trình duyệt | Canary `use-application-dns.net` → NXDOMAIN (Firefox tự tắt DoH); chặn `DOH_DOMAINS`; chính sách `DnsOverHttpsMode=off` / `DNSOverHTTPS.Enabled=false` | DoH lạ hoặc IP cài sẵn |
| 3 | DNS-over-TLS (cổng 853) | Ứng dụng/OS dùng DoT tới resolver ngoài | Chưa thử | Tên miền DoT phổ biến nằm trong `DOH_DOMAINS`; chặn cổng 853 bằng tường lửa Windows (người cấu hình) | Phụ thuộc cấu hình tường lửa |
| 4 | VPN / proxy công cộng | Cài app VPN hoặc đặt proxy trình duyệt | Chưa thử | Cài app VPN cần admin; app VPN có thể chặn theo tên/SHA-256 (`appcontrol.py`); miền nhà cung cấp VPN chặn theo danh mục | VPN bản portable |
| 5 | Truy cập trực tiếp bằng IP | Gõ `http://<IP>` bỏ qua DNS | Chưa thử | Chấp nhận rủi ro: DNS proxy không thấy; cần WFP (ngoài phạm vi). HTTPS theo IP thường lỗi chứng chỉ | Cần bộ lọc WFP |
| 6 | Safe Mode | Khởi động Safe Mode, service không chạy | Chưa thử | Vào Safe Mode/đổi cấu hình boot cần admin hoặc mật khẩu BitLocker; khóa theo giờ vẫn tính lại khi agent chạy lại | Biết mật khẩu admin/BIOS |
| 7 | Khởi động từ USB | Boot OS khác | Chưa thử | Mật khẩu BIOS/UEFI + tắt boot USB (phụ huynh cấu hình); ngoài phạm vi phần mềm | Ngoài phạm vi phần mềm |
| 8 | Tài khoản Windows khác | Đăng nhập tài khoản không gắn agent | Chưa thử | Agent chạy dạng service toàn máy (LocalSystem) nên DNS proxy áp cho mọi tài khoản; phụ huynh không đưa mật khẩu tài khoản khác | Tài khoản admin khác |
| 9 | Kết thúc tiến trình | Task Manager → End task agent | Tài khoản trẻ bị từ chối (video 4:44) | Service chạy LocalSystem: Standard user không kill được; bị kill thì Service Recovery khởi động lại (xem `docs/FAILOVER.md`) | Gián đoạn khoảng 5 giây |
| 10 | Đổi tên tệp exe | `game.exe` → `notepad.exe` | charmap.exe đổi tên thành game.exe vẫn bị đóng (video 3:17) | `appcontrol.py` đối chiếu SHA-256 tệp thực thi, không chỉ tên | Sửa nội dung tệp |
| 11 | Chỉnh đồng hồ hệ thống | Lùi giờ để được thêm quota/ra khỏi giờ cấm | Lùi 3 giờ: còn 119 → 118 phút, không tăng (video 4:44) | Đếm bằng đồng hồ đơn điệu; `Clock.tampered()` + đối chiếu `server_ts` mỗi heartbeat (`Clock.check_server`) | Chỉnh trước khi Agent chạy lúc ngoại tuyến |
| 12 | Sửa chính sách trong ProgramData | Sửa cache để gỡ luật | Chưa thử | Chính sách ký HMAC, agent từ chối bản bị sửa; ACL thư mục chỉ SYSTEM/Administrators ghi (`cache.secure_dir`) | Người có quyền admin |
| 13 | Rút mạng để thoát khóa | Ngắt mạng lâu dài | Chưa thử | Vẫn áp chính sách từ bộ đệm; sau `offline_grace_days` mới **fail-open** khóa giờ (quyết định của nhóm, xem THREATMODEL) | Có cảnh báo khi kết nối lại |

## M4. Đo hiệu năng

Script: `tools/measure_m4.py` (≥ 30 mẫu mỗi phép đo, ghi nối tiếp vào một CSV `metric,label,sample,value,unit`, in p50/p95/mean/max). Phân vị theo **nearest-rank**.

```powershell
# CPU/RAM agent: lúc rảnh và lúc cao điểm, 1 mẫu/giây
.venv\Scripts\python tools\measure_m4.py --out m4.csv -n 60 proc --pid <pid> --label idle
.venv\Scripts\python tools\measure_m4.py --out m4.csv -n 60 proc --pid <pid> --label peak
# DNS p50/p95: có agent (127.0.0.1) và không agent (đi thẳng upstream)
.venv\Scripts\python tools\measure_m4.py --out m4.csv -n 100 dns --resolver 127.0.0.1 --resolver 1.1.1.1
# Áp chính sách dashboard -> máy trẻ (dùng trẻ thử nghiệm: script ghi đè chính sách của trẻ đó)
.venv\Scripts\python tools\measure_m4.py --out m4.csv -n 30 policy --server https://<server>:8443 --ca certs\ca.pem --email <phụ huynh demo> --password <...> --child <id>
```

Phương pháp:
- **CPU/RAM**: `psutil.Process.cpu_percent(interval)` (% một lõi, trung bình trong khoảng) và RSS, đo theo `--pid` của tiến trình Python con (chạy trong venv thì `--name` có thể trúng tiến trình vỏ). Cao điểm được tạo bằng cách gửi liên tục khoảng 19 truy vấn DNS mỗi giây.
- **DNS**: `dnslib.DNSRecord.question(q).send()` gửi thẳng tới resolver, đo bằng `perf_counter`; xoay vòng 10 miền công khai an toàn (example.com, wikipedia.org, vnexpress.net, moet.gov.vn…). Truy vấn lỗi/timeout tính bằng giá trị timeout (không loại bỏ). Sau vòng đầu, cả agent và upstream đều trả từ cache — ghi rõ khi trình bày; muốn đo chưa cache thì chạy `ipconfig /flushdns` và khởi động lại agent trước khi đo, `-n 10` × nhiều lần.
- **Áp chính sách**: đăng nhập như phụ huynh, `PUT /policy/{child_id}` (đổi hạn mức 1 phút mỗi mẫu, nghỉ ngẫu nhiên 0–30 s giữa các mẫu); tính từ lúc gửi tới lúc nhật ký agent ghi đã tải luật mới. Lệnh `policy` của script tính tới khi dashboard báo thiết bị đã nhận luật, nên lâu hơn tối đa một chu kỳ heartbeat (60 s).
- **Lệnh khẩn**: gửi lệnh +15 phút qua dashboard, tính tới lúc nhật ký agent ghi đã nhận lệnh.

| Phép đo | Điều kiện | n | p50 | p95 | Trung bình | Max | Ghi chú |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CPU agent (%) | Rảnh | 60 | 1,6 | 3,1 | 1,9 | 4,7 | |
| CPU agent (%) | Cao điểm (19 truy vấn DNS/giây) | 60 | 3,1 | 6,2 | 3,8 | 9,4 | |
| RAM agent (MB) | Rảnh | 60 | 57,6 | 57,6 | 57,6 | 57,6 | |
| RAM agent (MB) | Cao điểm (19 truy vấn DNS/giây) | 60 | 57,8 | 57,8 | 57,7 | 57,8 | |
| Độ trễ DNS (ms) | Có agent (127.0.0.1) | 100 | 0,89 | 54,34 | 6,18 | 58,33 | |
| Độ trễ DNS (ms) | Không agent (upstream 1.1.1.1) | 100 | 53,18 | 60,54 | 53,73 | 87,75 | |
| Áp chính sách (s) | Dashboard → máy trẻ | 30 | 40,6 | 59,1 | 43,7 | 59,9 | từ lúc lưu tới lúc agent tải xong luật |
| Lệnh khẩn (s) | Lệnh +15 phút qua WebSocket | 30 | 0,008 | 0,010 | 0,008 | 0,011 | chung một máy; lệnh khóa đi cùng kênh, chưa đo riêng |

Nhận xét:
- DNS qua agent có trung vị 0,89 ms vì phần lớn truy vấn lặp lại được trả từ bộ nhớ đệm; p95 54,3 ms là các truy vấn phải hỏi upstream, gần bằng khi hỏi thẳng 1.1.1.1 (53,2 ms).
- Áp luật trung vị 40,6 s, lâu nhất 59,9 s, so với yêu cầu 60 s: đều đạt. Thời gian này phụ thuộc chu kỳ heartbeat 60 s.
- Lệnh khẩn dưới 0,1 s vì không qua mạng thật; đo giữa hai máy sẽ cao hơn.

## M5, M6

Xem `docs/FAILOVER.md`.
