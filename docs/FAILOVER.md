# Khả năng chịu lỗi (M5) và đồng bộ thời gian (M6)

Hằng số liên quan: `HEARTBEAT_SEC = 60`, `ACCESS_TOKEN_TTL_SEC = 900` (`shared/constants.py`); `Policy.offline_grace_days = 7` (`shared/schemas.py`); `Clock.TOLERANCE_SEC = 5`, `Clock.SERVER_TOLERANCE_SEC = 120` (`agent/ogk_agent/clock.py`).

## M5. Ba kịch bản lỗi

### 1. Máy trẻ mất mạng

- Agent tiếp tục áp **chính sách gần nhất trong bộ đệm** (`Cache.load_policy()`, đã kiểm chữ ký HMAC): quota, lịch, chặn ứng dụng, lọc DNS.
- DNS: miền bị chặn vẫn bị chặn (quyết định cục bộ). Miền được phép không phân giải được vì upstream không tới được → `SERVFAIL` thật, không giả lỗi.
- Sự kiện xếp hàng trong SQLite (`Cache.enqueue`), mỗi sự kiện có `idem_key`. Có mạng lại: đẩy lô ≤ 500, server bỏ trùng bằng `idem_key` (`INSERT … ON CONFLICT DO NOTHING`), agent `ack` khi nhận phản hồi → không mất, không trùng.
- **Fail-open** (quyết định nhóm): quá `offline_grace_days` ngày không đồng bộ được thì bỏ khóa theo giờ/lịch, **vẫn** lọc DNS và chặn ứng dụng từ bộ đệm, và ghi sự kiện để phụ huynh thấy khi có mạng lại. Lý do: không để trẻ bị khóa máy vô thời hạn vì lỗi hạ tầng (máy dùng để học), đổi lại chấp nhận trẻ có thể cố ý ngắt mạng lâu để thoát khóa giờ — phụ huynh thấy trong báo cáo.

### 2. Máy chủ ngừng hoạt động

- Như mất mạng đối với agent: heartbeat lỗi → thử lại theo chu kỳ, áp chính sách bộ đệm, sự kiện xếp hàng.
- Lệnh khẩn (khóa/mở/+giờ) không tới được; khi server sống lại, lệnh chưa giao (`CommandRow.delivered = False`) được trả trong heartbeat kế tiếp hoặc đẩy qua WebSocket khi agent kết nối lại.
- Access token có thể đã hết hạn (15 phút) → agent gọi `/enroll/refresh`; refresh token mất hiệu lực khi phụ huynh gỡ thiết bị hoặc sau 30 ngày không làm mới (`REFRESH_TTL_DAYS`).
- Dashboard không dùng được trong thời gian này; dữ liệu SQLite giữ nguyên.

### 3. Agent bị kết thúc

- Agent chạy dạng Windows Service tài khoản LocalSystem: tài khoản trẻ (Standard user) không có quyền dừng/kill. Không ẩn tiến trình/dịch vụ (đề cấm).
- Bị kill (bởi admin hoặc lỗi): **Service Recovery** của SCM khởi động lại, cấu hình khi cài, ví dụ:
  `sc.exe failure OgkAgent reset= 86400 actions= restart/5000/restart/5000/restart/60000`
- Khởi động lại: đọc bộ đệm (chính sách, `used_sec`/`used_day` trong kv) → quota đã dùng trong ngày **không** bị đặt lại; DNS proxy nghe lại 127.0.0.1:53. Trong vài giây chờ khởi động lại, truy vấn DNS lỗi (Windows dùng 127.0.0.1) → không phải lỗ hổng lọc.
- Tray: biểu tượng khay chạy cùng phiên người dùng; nếu không hiện được biểu tượng thì agent tự dừng (NT1, chống stalkerware).
- Gỡ hợp pháp: mật khẩu phụ huynh, có ghi sự kiện gỡ.

### Bảng đo

Cách đo: ghi giờ bắt đầu sự cố và giờ hệ thống hoạt động lại (đồng hồ bấm giờ hoặc dấu thời gian trong video/nhật ký sự kiện). ≥ 3 lần mỗi kịch bản, ghi trung bình.

| Kịch bản | Cách tạo sự cố | Hành vi mong đợi | Hành vi thực tế | Thời gian phục hồi (lần 1 / 2 / 3) | Mất/trùng sự kiện? |
| --- | --- | --- | --- | --- | --- |
| Mất mạng 10 phút | Tắt Wi-Fi/rút cáp | Vẫn chặn, vẫn đếm giờ; có mạng lại thì đồng bộ ≤ 1 heartbeat | Chưa thử | Chưa thử | Chưa thử |
| Mất mạng > `offline_grace_days` | Đặt `offline_grace_days` nhỏ trong chính sách thử | Fail-open khóa giờ, vẫn lọc DNS/app, có sự kiện | Chưa thử | Chưa thử | Chưa thử |
| Server dừng 10 phút | Dừng uvicorn | Như mất mạng; lệnh chờ giao khi server lên | Đúng như mong đợi (28/12/2026): phút thứ 5 vẫn chặn `abc.trochoi.example`, vẫn đếm thêm 592 s; lệnh +15 phút xếp sẵn trong CSDL được giao khi server lên | 4,0 s / chưa đo / chưa đo | Không mất, không trùng (18/18) |
| Agent bị kill | `taskkill /F` bằng tài khoản admin | Service Recovery khởi động lại ~5 s, quota giữ nguyên | Sau `Stop-Process`, dịch vụ OgkAgent trở lại Running (video 4:44); chưa đo thời gian và quota | Chưa thử | Chưa thử |
| Kill bằng tài khoản trẻ | Task Manager → End task | Bị từ chối (Access denied) | Bị từ chối (video 4:44) | — | — |

## M6. Đồng bộ thời gian

- **Đồng hồ đơn điệu**: thời lượng dùng máy được cộng bằng `time.monotonic()` (`Clock.elapsed()`), không bị ảnh hưởng khi chỉnh đồng hồ hệ thống. Lùi đồng hồ 3 giờ không làm tăng quota.
- **Phát hiện chỉnh đồng hồ cục bộ**: `Clock.tampered()` so độ trôi giữa đồng hồ treo tường và đồng hồ đơn điệu; lệch > `TOLERANCE_SEC` (5 s) → báo một lần mỗi lần chỉnh, neo lại mốc, agent ghi sự kiện.
- **Đối chiếu server mỗi heartbeat**: `HeartbeatReply.server_ts` (giờ server, Unix) → `Clock.check_server(server_ts)` lưu độ lệch và trả True nếu lệch > `SERVER_TOLERANCE_SEC` (120 s, chừa trễ mạng). `Clock.trusted_now()` = mốc ban đầu + thời gian đơn điệu + độ lệch server — dùng để quyết định lịch và "sang ngày mới".
- **Ngưỡng cảnh báo**: 5 s (chỉnh cục bộ), 120 s (so với server). Báo cáo trên server chia ngày theo giờ Việt Nam (`server/app/config.py: TZ`), dùng `ts` của sự kiện.
- Giới hạn: khi offline từ lúc khởi động, `trusted_now()` chỉ dựa vào giờ máy lúc agent khởi động; trẻ chỉnh giờ trước khi agent chạy thì chỉ phát hiện được ở heartbeat đầu tiên có mạng.

### Bảng đo

| Thử nghiệm | Hành vi mong đợi | Thực tế | Thời gian phát hiện |
| --- | --- | --- | --- |
| Lùi đồng hồ 3 giờ khi đang dùng | Quota không tăng, có sự kiện | Còn 119 → 118 phút, không tăng (27/12/2026); cảnh báo thấy ở lần quay khác | Chưa đo |
| Tiến đồng hồ sang ngày mai | Không được quota ngày mới; lệch server bị phát hiện | Đúng như mong đợi (28/12/2026): `used_day` giữ ngày 28, số giờ đã dùng không bị đặt lại. Máy chủ chạy cùng máy nhưng dùng đồng hồ đơn điệu để giữ giờ đúng | Khoảng 1 s; máy chủ nhận cảnh báo sau 40 s (heartbeat kế tiếp) |
| Chỉnh giờ khi mất mạng rồi bật mạng | Phát hiện ở heartbeat kế tiếp (≤ 60 s) | Chưa thử | Chưa thử |
