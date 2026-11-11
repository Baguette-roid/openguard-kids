# API Contract (nguồn chân lý: `shared/schemas.py`)

| Method | Đường dẫn | Người gọi | Mô tả | Trạng thái |
| --- | --- | --- | --- | --- |
| POST | /auth/login | Phụ huynh | Argon2id, khóa 15 phút sau 5 lần sai | TODO An |
| POST | /enroll/code | Phụ huynh | Tạo mã 8 ký tự, hạn 10 phút | TODO An |
| POST | /enroll | Agent | `EnrollRequest` → `TokenPair` | TODO An |
| GET | /policy | Agent | `SignedPolicy` (HMAC) | TODO An |
| PUT | /policy/{child_id} | Phụ huynh | Tăng version, ghi audit | TODO An |
| POST | /heartbeat | Agent | `Heartbeat` → `HeartbeatReply`, mỗi 60s | Xong (khung) |
| POST | /events | Agent | `EventBatch`, chống trùng bằng `idem_key` | Xong (khung) |
| WS | /commands/ws | Agent | lock / unlock / add_time, < 5 giây | TODO An |
| GET | /reports/... | Phụ huynh, trẻ | Theo ngày/tuần, top 10 | TODO An |
| GET | /audit | Phụ huynh, trẻ | Nhật ký thay đổi luật (NT5) | TODO An |

Ghi chú: `idem_key` là trường truyền tải để chống trùng (đề yêu cầu idempotency ở 4.3), không lưu thành dữ liệu cá nhân thêm.
