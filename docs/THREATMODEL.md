# Mô hình mối đe dọa (STRIDE)

Tài sản: dữ liệu sử dụng của trẻ (siêu dữ liệu 7 trường), tài khoản phụ huynh, chính sách, token thiết bị, khóa `OGK_DATA_KEY`.
Kẻ tấn công: người ngoài trên mạng LAN/Internet, **chính trẻ** (tài khoản Standard trên máy của mình), người lớn muốn dùng sản phẩm để theo dõi người khác.

| # | Loại | Mối đe dọa | Biện pháp | Rủi ro còn lại |
| --- | --- | --- | --- | --- |
| 1 | S | Giả mạo agent / giả mạo server (MITM) | Token thiết bị 15 phút + refresh xoay vòng, server chỉ lưu SHA-256 của token (`security.token_hash`); TLS + agent ghim SPKI (`PINNED_CERT_SHA256`, `server/make_certs.py`) | Ai lấy được refresh token trên máy (cần quyền admin đọc ProgramData) mạo danh được thiết bị tới khi phụ huynh gỡ thiết bị; refresh token hạn 30 ngày nhưng được gia hạn mỗi lần xoay vòng. CA tự ký chỉ hợp lệ trong lab |
| 2 | T | Sửa chính sách trên đĩa hoặc trên đường truyền | HMAC-SHA256 theo khóa riêng mỗi thiết bị (`sign_policy`/`verify_policy`, so sánh hằng thời gian); ACL ProgramData chỉ SYSTEM/Administrators ghi; số phiên bản tăng dần | Khóa HMAC nằm cùng máy với agent: người có quyền admin đọc được khóa và tự ký. Trẻ không có admin thì không làm được |
| 3 | R | Phụ huynh chối đã đổi luật; trẻ chối đã gửi yêu cầu | Audit log mọi thay đổi: ai, lúc nào, IP (mã hóa AES-GCM), giá trị cũ/mới; trẻ xem được (NT5) | Audit nằm cùng DB, admin server sửa được trực tiếp (không có chuỗi băm/ghi một lần). Chấp nhận cho phạm vi lab |
| 4 | I | IDOR: phụ huynh A đọc dữ liệu con của B; trẻ đọc dữ liệu anh/chị | Điều kiện sở hữu nằm trong câu truy vấn (`deps.owned_child`, join `Child.parent_id` ở `revoke`); `child-view` chỉ thấy `child_id` của mình; admin không xem dữ liệu trẻ | Endpoint mới quên gọi `owned_child` sẽ hở — có test IDOR cho các endpoint hiện có, phải thêm khi thêm endpoint |
| 5 | D | Spam đăng nhập, dò mã ghép đôi, spam heartbeat/sự kiện | Rate limit theo IP: login 20/15 phút, enroll 10/10 phút; 120 yêu cầu/phút mỗi thiết bị; đổi mật khẩu 5 lần/15 phút; khóa tài khoản 15 phút sau 5 lần sai; lô sự kiện ≤ 500; body ≤ 1 MB | Rate limit trong RAM một tiến trình (mất khi khởi động lại, không chia sẻ giữa worker). Body chunked không có Content-Length thoát giới hạn 1 MB. Kẻ xấu có thể cố ý khóa tài khoản phụ huynh 15 phút |
| 6 | E | Trẻ nâng quyền Administrators để gỡ agent, đổi DNS | Tài khoản trẻ là Standard user (hướng dẫn trong README); service chạy LocalSystem; gỡ hợp pháp cần mật khẩu phụ huynh | Nếu phụ huynh cho trẻ dùng tài khoản admin thì mọi biện pháp cục bộ đều vượt được — nêu rõ trong hướng dẫn cài |
| 7 | — | **Trẻ là kẻ tấn công** (đổi DNS, DoH/DoT, VPN, IP trực tiếp, Safe Mode, boot USB, tài khoản khác, kill tiến trình, chỉnh đồng hồ, đổi tên exe) | Xem bảng M3 trong `docs/BaoCaoKyThuatMang.md`: canary DoH + chặn `DOH_DOMAINS`, SHA-256 exe, đồng hồ đơn điệu + `server_ts`, Service Recovery, Standard user | Truy cập bằng IP trực tiếp, VPN cài sẵn, boot USB/Safe Mode không chặn được bằng DNS proxy (cần WFP/BIOS). Fail-open sau `offline_grace_days`: ngắt mạng ≥ 7 ngày thì hết khóa giờ (vẫn lọc web/app, có sự kiện) |
| 8 | — | **Lạm dụng làm stalkerware** (cài lên máy người lớn để theo dõi) | Không chế độ ẩn; biểu tượng khay bắt buộc, không hiện được thì agent tự dừng; thông báo khi khởi động; chỉ thu siêu dữ liệu (không URL, tiêu đề, phím gõ, ảnh màn hình); admin server không xem được dữ liệu trẻ; ghép đôi cần xác nhận đồng ý của cha mẹ (ghi audit) | Người có quyền admin trên máy nạn nhân vẫn cài được; khi đó nạn nhân thấy biểu tượng và thông báo — đây là hàng rào chính, không có kiểm tra tuổi |
| 9 | I | Lộ DB server (sao lưu, đánh cắp tệp SQLite) | AES-GCM cho tên trẻ, ghi chú/phản hồi yêu cầu, IP audit, khóa chính sách thiết bị; khóa chỉ từ biến môi trường `OGK_DATA_KEY`, thiếu thì server không chạy; mật khẩu Argon2id; token chỉ lưu băm | Sự kiện (tên app, tên miền) không mã hóa để còn thống kê được. Khóa nằm trong môi trường tiến trình server |
| 10 | S | Đánh cắp phiên web / CSRF | Cookie HttpOnly + Secure + SameSite=Lax, hạn 12 giờ, đăng xuất xóa phiên phía server; CSRF token theo phiên cho mọi thao tác ghi (so sánh hằng thời gian); vé child-link dùng một lần, sống 60 giây | Chưa có timeout khi không hoạt động. Đã có CSP, X-Frame-Options, HSTS |

## Quyết định thiết kế đã chốt

- **Fail-open sau `offline_grace_days`** (mặc định 7 ngày, phụ huynh chỉnh được): quá hạn không đồng bộ thì bỏ khóa theo giờ/lịch, vẫn lọc DNS và chặn ứng dụng từ bộ đệm, ghi sự kiện. Lý do: máy là công cụ học tập — không khóa trẻ vô thời hạn vì lỗi hạ tầng (server hỏng, đổi mạng). Rủi ro chấp nhận: trẻ cố ý ngắt mạng lâu để thoát khóa giờ; phụ huynh thấy sự kiện khi có mạng lại. Chi tiết: `docs/FAILOVER.md`.
- **Giữ `edu.vn` trong `ALWAYS_ALLOW_DOMAINS`** (NT6): miễn chặn mọi cổng trường học Việt Nam thay vì liệt kê từng trường. Rủi ro chấp nhận: một trang `*.edu.vn` có nội dung không phù hợp hoặc bị chiếm quyền thì không chặn được; đổi lại không bao giờ chặn nhầm trang học tập của trẻ.

## Checklist OWASP ASVS 4.0 Level 1 (các mục liên quan)

Đánh dấu dựa trên code `server/app/` ngày 2026-12-20. `[x]` đã đạt, `[ ]` chưa, `[~]` một phần.

### V2 Xác thực

- [x] 2.1.1 Mật khẩu ≥ 10 ký tự (đề yêu cầu 10; ASVS là 12) — `security.hash_password`
- [ ] 2.1.2 Cho phép mật khẩu ≥ 64 ký tự và giới hạn trên tối đa 128 — chưa đặt giới hạn trên (Argon2 chịu được, nhưng chưa có kiểm tra rõ)
- [ ] 2.1.7 Kiểm tra mật khẩu bị lộ (breached list) — chưa
- [x] 2.1.5/2.1.6 Người dùng tự đổi mật khẩu — `auth.change_password`
- [x] 2.2.1 Chống dò mật khẩu: khóa 15 phút sau 5 lần sai + rate limit 20 lần/15 phút/IP — `routers/auth.py`
- [ ] 2.2.3 Thông báo khi thay đổi thông tin xác thực — chưa
- [x] 2.4.1 Lưu mật khẩu bằng hàm băm chậm có muối (Argon2id, passlib)
- [x] 2.5.x Bí mật ngẫu nhiên đủ dài: token/CSRF `secrets.token_urlsafe(32)`, mã ghép đôi 8 ký tự hạn 10 phút dùng một lần + rate limit
- [~] 2.2.2 Không lộ tài khoản tồn tại: lỗi sai mật khẩu chung một câu, nhưng thông báo "tài khoản đang tạm khóa" (HTTP 423) cho biết email có tồn tại
- [ ] 2.8 TOTP hai yếu tố — chưa (điểm cộng của đề)

### V3 Quản lý phiên

- [x] 3.2.1 Tạo token phiên mới mỗi lần đăng nhập — `deps.start_session`
- [x] 3.2.3 Token chỉ trong cookie, không trên URL (ngoại lệ: vé child-link một lần, 60 giây, đổi ngay thành phiên cookie)
- [x] 3.3.1 Đăng xuất hủy phiên phía server — `auth.logout`
- [x] 3.3.2 Hạn phiên tuyệt đối 12 giờ — `config.SESSION_HOURS`
- [x] 3.4.1–3.4.3 Cookie `Secure`, `HttpOnly`, `SameSite=Lax` (Secure chỉ tắt khi `OGK_COOKIE_SECURE=0` để chạy thử)
- [ ] 3.3.x Hết phiên khi không hoạt động — chưa (chỉ hạn tuyệt đối)
- [x] 3.5.x Token API thiết bị: access 15 phút, refresh xoay vòng, thu hồi khi gỡ thiết bị — `routers/enroll.py`

### V4 Kiểm soát truy cập

- [x] 4.1.1 Kiểm tra quyền phía server, không chỉ ẩn nút — dependency `parent_session`/`any_session`/`admin_session`/`current_device`
- [x] 4.1.3 Đặc quyền tối thiểu: 3 vai trò parent / child-view / admin; admin chỉ quản lý tài khoản, không xem dữ liệu trẻ
- [x] 4.2.1 Chống IDOR: điều kiện sở hữu trong câu truy vấn — `deps.owned_child`; sự kiện lấy `device_id`/`child_id` từ token, không tin dữ liệu gửi lên (`routers/events.py`)
- [x] 4.2.2 CSRF cho mọi thao tác ghi — `deps.check_csrf`, `parent_write`, `any_write`
- [ ] 4.3.1 Giao diện quản trị dùng MFA — chưa

### V5 Kiểm tra dữ liệu vào / mã hóa đầu ra

- [x] 5.1.3 Kiểm tra dữ liệu vào bằng Pydantic (`shared/schemas.py`): độ dài, enum, ma trận lịch 7×48, lô ≤ 500 sự kiện
- [x] 5.1.4 Từ chối `subject` dạng URL (`not_url`), kiểm tra tên miền (`DOMAIN_RE`) và SHA-256 (`SHA_RE`) trong form chính sách
- [x] 5.2/5.3 Mã hóa đầu ra: Jinja2 tự escape HTML trong template `.html`
- [x] 5.3.4 Truy vấn tham số hóa qua SQLAlchemy ORM, không ghép chuỗi SQL
- [ ] 5.x Danh sách cho phép cho `Host`/redirect — trang `/blocked?subject=` chỉ hiển thị (đã escape), chưa kiểm tra định dạng tên miền

### V6 Mật mã khi lưu trữ

- [x] 6.2.1 Dùng thư viện chuẩn: AES-256-GCM (`cryptography`), nonce ngẫu nhiên 12 byte mỗi lần — `crypto.py`
- [x] 6.2.x HMAC-SHA256 cho chính sách, so sánh `hmac.compare_digest`
- [x] 6.4.1 Khóa không hardcode: `OGK_DATA_KEY` từ biến môi trường, thiếu/sai độ dài thì server không khởi động
- [ ] 6.4.2 Xoay khóa — chưa có quy trình đổi `OGK_DATA_KEY` (đổi khóa làm dữ liệu cũ không đọc được)
- [x] 6.3.1 Số ngẫu nhiên an toàn: `secrets`, `os.urandom`

### V8 Bảo vệ dữ liệu

- [x] 8.3.1 Dữ liệu nhạy cảm không đặt trên URL (trừ vé child-link một lần)
- [x] 8.3.4 Chỉ thu siêu dữ liệu 7 trường; bảng mục đích ↔ thời hạn ↔ người xem trong `docs/PRIVACY.md`
- [x] 8.3.2 Người dùng xóa được dữ liệu: "Xóa toàn bộ dữ liệu của con tôi" xóa trên server + phát lệnh xóa bộ đệm agent
- [x] 8.3.8 Thời hạn lưu 90 ngày, tác vụ xóa tự động hằng ngày — `main.purge_daily`
- [x] 8.3.x Không gửi dữ liệu cho bên thứ ba: dashboard không dùng CDN/font/analytics ngoài
- [x] 8.1.1 `Cache-Control: no-store` cho mọi trang trừ `/static/` — `main.security_headers`

### V9 Truyền thông

- [x] 9.1.1 TLS cho mọi kết nối (uvicorn `--ssl-*`, README); Python ≥ 3.10 mặc định chỉ TLS ≥ 1.2
- [x] 9.1.2/9.2.1 Chứng chỉ: CA tự ký cho lab (`server/make_certs.py`), agent ghim SPKI — agent từ chối khi pin không khớp (`tests/test_sync.py`)
- [x] 9.1.x HSTS `Strict-Transport-Security` — `main.security_headers`
- [x] 14.4 (liên quan) CSP, `X-Frame-Options`/`frame-ancestors`, `X-Content-Type-Options` — `main.security_headers`
