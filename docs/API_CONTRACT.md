# API Contract (nguồn chân lý: `shared/schemas.py`)

Chốt ngày 2026-11-24. Đổi `shared/schemas.py` thì sửa file này và ghi vào mục Thay đổi ở cuối.

## Xác thực

| Người gọi | Cách xác thực |
| --- | --- |
| Agent | `Authorization: Bearer <access_token>`. Access sống 15 phút (`TokenPair.expires_in`), hết hạn thì gọi `/enroll/refresh`. Server chỉ lưu SHA-256 của token. |
| Phụ huynh / trẻ (trình duyệt) | Cookie `ogk_session` (HttpOnly, Secure, SameSite=Lax, 12 giờ), phiên lưu phía server. |
| Thao tác ghi từ trình duyệt | Thêm CSRF: trường form `csrf` hoặc header `X-CSRF-Token` (giá trị nằm sẵn trong mọi trang). |

Vai trò: `parent` (chỉ thấy con của mình, kiểm tra trong câu truy vấn), `child-view` (chỉ thấy đúng một trẻ, không thấy IP/email trong nhật ký), `admin` (chỉ tạo tài khoản phụ huynh, không xem dữ liệu trẻ). Truy cập con của người khác trả 404.

Giới hạn chung: body lớn hơn 1 MB trả 413. Mỗi thiết bị tối đa 120 yêu cầu/phút cho mọi endpoint dùng Bearer (quá thì 429, agent chuyển chế độ offline và gửi lại sau). `/auth/change-password` tối đa 5 lần/15 phút/tài khoản (429).

## Agent ↔ Server

| Method | Đường dẫn | Vào | Ra | Ghi chú |
| --- | --- | --- | --- | --- |
| POST | /enroll | `EnrollRequest` | `TokenPair` | Mã 8 ký tự, dùng một lần, hạn 10 phút. 400 nếu sai/hết hạn, 429 nếu > 10 lần/10 phút/IP. Lưu `policy_key` để kiểm chữ ký. |
| POST | /enroll/refresh | `RefreshRequest` | `TokenPair` | Xoay vòng: refresh cũ hết hiệu lực ngay. 401 nếu thiết bị đã bị gỡ. |
| POST | /heartbeat | `Heartbeat` | `HeartbeatReply` | Mỗi 60 giây. `used_sec` = số giây đã dùng hôm nay (đã trừ khóa/idle). `bonus_sec` = giờ phụ huynh cho thêm hôm nay (mặc định 0, agent cũ không gửi vẫn chạy). `open_sec` = số giây còn được mở ngoài lịch (mặc định 0). Agent gửi thêm một nhịp ngay sau khi nhận lệnh. `server_ts` để phát hiện chỉnh đồng hồ. Trả lệnh chưa giao. |
| GET | /policy | — | `SignedPolicy` | Gọi khi `policy_version` trong heartbeat lớn hơn bản đang có. `sig` = HMAC-SHA256(policy_key, `policy.model_dump_json()`). Chưa có luật thì trả bản mặc định 6–11 tuổi, `version = 0`. |
| POST | /events | `EventBatch` (≤ 500) | `{accepted, duplicates}` | Chống trùng bằng `idem_key`. `subject` chứa `/ : ? # @ \` bị từ chối (422). `device_id` phải khớp token (403). |
| WS | /commands/ws | header `Authorization` | JSON `Command` | Server đẩy lệnh < 5 giây. Agent có thể gửi chuỗi bất kỳ để giữ kết nối. Token sai: đóng mã 4401. Lệnh đã đẩy qua WS không lặp lại ở heartbeat; agent vẫn nên bỏ qua `id` đã xử lý. |
| POST | /requests | `ChildRequestIn` | `ChildRequestOut` | Nút "Xin thêm giờ" / "Em nghĩ trang này bị chặn nhầm" trên tray. Tối đa 10 yêu cầu chờ (429). |
| GET | /requests | — | `list[ChildRequestOut]` | 20 yêu cầu gần nhất kèm trả lời của phụ huynh (NT3). |
| POST | /auth/child-link | — | `{url}` | Tray mở `url` trong trình duyệt để vào màn hình của trẻ (vé dùng một lần, 60 giây). |

Lệnh (`CommandKind`): `lock`, `unlock`, `add_time` (`minutes = 15`), `wipe` (xóa hàng đợi sự kiện và bộ đệm của agent; luật vẫn giữ).

## Dashboard (form HTML, cần phiên + CSRF)

| Method | Đường dẫn | Việc |
| --- | --- | --- |
| POST | /auth/login, /auth/logout | Đăng nhập (Argon2id, khóa 15 phút sau 5 lần sai, 20 lần/15 phút/IP), đăng xuất xóa phiên phía server |
| POST | /auth/parents | Admin tạo tài khoản phụ huynh |
| POST | /children | Thêm con |
| POST | /enroll/code | Tạo mã ghép đôi, bắt buộc `consent=true` (ghi nhận đồng ý của cha mẹ vào nhật ký) |
| POST | /devices/{id}/revoke | Gỡ thiết bị: token bị hủy ngay |
| PUT | /policy/{child_id} | JSON `Policy`, server tự đặt `version`, `child_id`, `rule_author` |
| POST | /policy/{child_id}/form | Form "Lưu luật" |
| POST | /commands/{child_id} | `cmd` = lock / unlock / add_time |
| POST | /requests/{id}/decide | `decision` = grant / deny, `reply`. Đồng ý "thêm giờ" gửi `add_time` (cộng vào hạn mức và mở máy từng ấy phút kể cả ngoài lịch, trừ khi phụ huynh đang khóa máy); đồng ý "chặn nhầm" thêm tên miền vào `allowed_domains` |
| POST | /child/requests | Trẻ gửi yêu cầu từ màn hình web. Yêu cầu giống hệt đang chờ thì giữ một, cập nhật lời nhắn |
| POST | /children/{child_id}/wipe | Xóa sự kiện, yêu cầu, nhật ký của trẻ + gửi lệnh `wipe` |
| GET | /reports/{child_id}, /reports/{child_id}/week.csv | Báo cáo 7 ngày (JSON / CSV) |
| GET | /audit/{child_id} | Nhật ký thay đổi luật |

## Quy ước báo cáo

- Phút theo ngày = tổng `duration_sec` của `app_stop`. **Agent chỉ phát `app_stop` cho ứng dụng ở cửa sổ trước**, nếu không thời lượng bị cộng trùng.
- "Hôm nay" lấy `used_sec` lớn nhất từ heartbeat trong ngày; chưa có heartbeat thì dùng tổng `app_stop`. `quota_today_min` = hạn mức + `bonus_sec` của chính máy đó; đang mở thêm ngoài lịch thì chỉ tính tới lúc hết giờ mở thêm.
- `closed`: `"parent"` (phụ huynh khóa), `"schedule"` (ngoài lịch) hoặc rỗng. Máy đang nối thì theo `locked` của heartbeat, mất nối thì xét theo lịch.
- Tên miền xếp theo số lượt `domain_query` (không có thời lượng).
- Ngày chia theo giờ Việt Nam (UTC+7).
- Dữ liệu (sự kiện, yêu cầu, nhật ký, lệnh) tự xóa sau 90 ngày.

Ghi chú: `idem_key` là trường truyền tải để chống trùng (đề yêu cầu idempotency ở 4.3), không lưu thành dữ liệu cá nhân thêm.

## Thay đổi

- 2026-11-25: thêm `EventType.clock_tamper` (agent phát khi đồng hồ máy bị chỉnh lệch, `subject = "clock"`). Thêm `EventType.agent_status` (`subject` = `uninstall` | `tray_missing` | `offline_fail_open`). Server lưu `type` dạng chuỗi nên không cần migration.
- 2026-11-25 (quy ước agent): ở `app_mode = allow`, `AppRule` có `group` là luật ngân sách nhóm (`group_budgets_min`), không phải luật chặn.
