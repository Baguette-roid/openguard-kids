# Mô hình mối đe dọa (STRIDE) — tối thiểu 8

| # | Loại | Mối đe dọa | Biện pháp | Rủi ro còn lại |
| --- | --- | --- | --- | --- |
| 1 | S | Giả mạo agent | Token thiết bị + cert pinning | TODO |
| 2 | T | Sửa chính sách trên đĩa | HMAC, ACL ProgramData | TODO |
| 3 | R | Phụ huynh chối thay đổi luật | Audit log (ai, IP, cũ/mới) | TODO |
| 4 | I | IDOR đọc dữ liệu trẻ khác | Kiểm tra sở hữu ở tầng truy vấn | TODO |
| 5 | D | Spam heartbeat/login | Rate limit | TODO |
| 6 | E | Trẻ nâng quyền Administrators | Tài khoản trẻ không phải admin | TODO |
| 7 | — | **Trẻ là kẻ tấn công** (bypass DNS/DoH/VPN/Safe Mode) | Xem M3 | TODO |
| 8 | — | **Lạm dụng làm stalkerware** | Không chế độ ẩn, tray bắt buộc, tự dừng | TODO |
