# Khai báo sử dụng AI

| Phần | Công cụ | Người dùng | Cách kiểm chứng |
| --- | --- | --- | --- |
| Khung dự án (scaffold) | Claude | An | Chạy pytest, đọc lại từng file |
| Giao diện `dashboard/` (template, CSS, JS), `server/app/routers/pages.py`, `demo_data.py`, `tests/test_pages.py` | Claude Code (Fable) | (điền tên) | 26 test pytest xanh; soát ảnh chụp ở 360px và 1280px |
| Kế hoạch `log.md`, `CLAUDE.md`, chọn skill trong `.claude/skills/` | Claude Code (Fable) | (điền tên) | Đối chiếu từng mục với đề bài và `PHAN_CONG.md` |
| Agent lõi: Kiến trúc Two-Process, Service SYSTEM, IPC 127.0.0.1 token, `clock.py`, `screentime.py`, `schedule.py`, `appcontrol.py` (SHA-256 + cache), `cache.py` (SQLite ProgramData ACL), `sync_client.py` (HMAC verify, flush, WS), `service.py`, `tray/ui.py` (NT1, NT3, NT5) | Google Antigravity / Claude Code | Phạm Viết Huy | Chạy 15 ca kiểm thử trong `tests/test_agent_core.py`, tổng 41/41 test xanh; kiểm tra chặt chẽ logic đếm giờ đơn điệu, cơ chế chống lùi đồng hồ, băm file, chữ ký HMAC, phân quyền ACL và giao tiếp IPC |
| Báo cáo kỹ thuật tích hợp Agent lõi (`docs/BAO_CAO_AGENT_LOI.md`) | Google Antigravity | Phạm Viết Huy | Rà soát từng mục kỹ thuật, đối chiếu 100% với code hiện thực và lược đồ `shared/schemas.py`, `shared/constants.py` |
