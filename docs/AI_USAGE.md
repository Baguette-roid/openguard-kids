# Khai báo sử dụng AI

An dùng Claude Code; Huy và Duy dùng Antigravity (chạy model Gemini) và Claude. AI hỗ trợ viết mã nguồn cài đặt; nhóm chọn thiết kế và tích hợp. Bản đầy đủ: `docs/AI_USAGE.docx`, trùng với Chương 4 của `docs/BaoCao.docx`.

| Phần | Công cụ | Phụ trách | Đã kiểm chứng |
| --- | --- | --- | --- |
| Khung dự án, kế hoạch công việc | Claude, Claude Code | An | Đối chiếu với đề và `PHAN_CONG.md` |
| Máy chủ: đăng nhập, ghép máy, luật, lệnh, báo cáo, nhật ký, mã hóa, migration; PRIVACY, THREATMODEL | Claude Code | An | `test_auth.py`, `test_flows.py`, `test_server.py`, `test_security_hardening.py` |
| Agent: đếm giờ, chặn ứng dụng, đồng bộ, dịch vụ, khay hệ thống, script cài | Antigravity (Gemini), Claude | Huy | `test_limits.py`, `test_appcontrol_cache.py`, `test_sync.py`|
| Bộ lọc DNS, danh mục 244 tên miền, bộ 60 tên miền kiểm thử, `measure_m4.py`, khung M1–M6 | Antigravity (Gemini), Claude | Duy | `test_dns_filter.py` (30/30 chặn, 30/30 không chặn nhầm), `test_dns_proxy.py`, `test_measure.py`; phần đặt DNS IPv6 và tắt DoH trong script cài chưa thử trên máy trẻ |
| Giao diện phụ huynh và trẻ | Claude Code| An | `test_pages.py`; xem ảnh chụp cỡ máy tính và điện thoại; AI đóng vai người dùng để tìm lỗi, không phải khảo sát thật |
| Chạy máy chủ: `start.ps1`, chứng chỉ, `deploy-vps.sh` | Claude Code | Nhóm | `test_make_certs.py`; chạy trên bản sao sạch và Ubuntu 24.04 trong Docker |
| Rà soát lỗ hổng bảo mật, viết kiểm thử tự động | Antigravity (Gemini), Claude Code | Nhóm | Đọc lại từng bản vá, chạy bộ pytest |
| Vẽ 8 sơ đồ kỹ thuật, biên tập | Antigravity (Gemini) | Nhóm | Đọc duyệt, đối chiếu số liệu với mã nguồn |
| Hỗ trợ video, đo đạc và biên tập báo cáo: dựng video từ clip và giọng nhóm tự thu, quay 4 cảnh màn hình; chạy phép đo M4, thử M5/M6, bắt gói M1; soạn Chương 3–4, sửa câu chữ | Claude Code | Nhóm | Phần mềm chạy thật, số liệu đo ngày 27–28/12/2026 |
