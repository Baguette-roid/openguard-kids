# Khai báo sử dụng AI

Nhóm dùng Claude và Claude Code (Fable, Opus 5.5, Opus 5.6) để viết phần lớn mã nguồn và bản nháp tài liệu, theo đề bài và yêu cầu của nhóm.

| Phần | Công cụ | Phụ trách | Đã kiểm chứng |
| --- | --- | --- | --- |
| Khung dự án, kế hoạch công việc | Claude, Claude Code | An, nhóm | Đối chiếu với đề và `PHAN_CONG.md` |
| Máy chủ: đăng nhập, ghép máy, luật, lệnh, báo cáo, nhật ký, mã hóa, migration | Claude Code | An | `test_auth.py`, `test_flows.py`, `test_server.py`, `test_security_hardening.py` |
| Agent: đếm giờ, chặn ứng dụng, đồng bộ, dịch vụ, khay hệ thống, script cài | Claude Code | Huy | `test_limits.py`, `test_appcontrol_cache.py`, `test_sync.py`; script cài chưa thử trên máy sạch |
| Bộ lọc DNS, danh mục và bộ tên miền kiểm thử | Claude Code | Huy | `test_dns_filter.py` (30/30 chặn, 30/30 không chặn nhầm), `test_dns_proxy.py`; phần đặt DNS IPv6 và tắt DoH trong script cài chưa thử trên máy trẻ |
| Giao diện phụ huynh và trẻ | Claude Code; skill frontend-design, impeccable, emil-design-eng | An | `test_pages.py`; xem ảnh chụp cỡ máy tính và điện thoại; AI đóng vai người dùng để tìm lỗi, không phải khảo sát thật |
| Chạy máy chủ: `start.ps1`, chứng chỉ, `deploy-vps.sh` | Claude Code | Nhóm | `test_make_certs.py`; chạy trên bản sao sạch và Ubuntu 24.04 trong Docker; chưa chạy trên VPS thật |
| Công cụ đo M4; nháp M1–M6, PRIVACY, THREATMODEL, API_CONTRACT, README | Claude Code | An, Huy | `test_measure.py` |
| Kịch bản quay video | Claude Code | Duy | Nhóm diễn thử, tự quay và tự nói |
| Video nháp `demo/video.mp4` | Claude Code, VieNeu-TTS (giọng đọc) | Nhóm | Sẽ thay bằng video nhóm tự quay |

## Nhóm quyết định

- Hướng giao diện: trang trẻ sinh động theo giờ trong ngày, trang phụ huynh gọn và cố định; không quá trẻ con.
- Sửa ý nghĩa mặt trăng: trăng lên đỉnh là hết giờ, vì "trăng lặn là đi ngủ" không hợp lý.
- Cho thêm giờ ngoài lịch thì máy mở đúng 15 phút.
- Không dùng Tailscale; chạy máy chủ trong mạng LAN theo đề.
