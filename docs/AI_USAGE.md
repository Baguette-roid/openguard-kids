# Khai báo sử dụng AI

Công cụ: Claude (claude.ai) và Claude Code (model Fable, Opus 5.5). Mọi phần AI viết đều được người phụ trách đọc lại và chạy kiểm thử trước khi gộp.

| Phần | Công cụ | Người phụ trách | Kiểm chứng |
| --- | --- | --- | --- |
| Khung dự án | Claude | An | Chạy pytest, đọc lại từng file |
| Kế hoạch công việc theo đề | Claude Code | Nhóm | Đối chiếu với đề và `PHAN_CONG.md` |
| Server: auth, enroll, policy, lệnh/WebSocket, reports, audit, mã hóa, migration, seed, chứng chỉ; `API_CONTRACT.md` | Claude Code | An | Test `test_auth.py`, `test_flows.py`; chạy qua TLS với dữ liệu seed |
| Dashboard phụ huynh và màn hình trẻ | Claude Code | An | `test_pages.py`; xem ảnh chụp ở 390px và 1280px |
| Agent lõi: đếm giờ, lịch, đồng hồ, kiểm soát ứng dụng, cache, sự kiện | Claude Code | Duy | `test_limits.py`, `test_appcontrol_cache.py` |
| Agent: đồng bộ, service, tray, script cài/gỡ | Claude Code | Duy | `test_sync.py` với server thật qua TestClient; tray và script cài chưa thử trên máy sạch |
| DNS proxy, danh mục tên miền, bộ 60 miền kiểm thử | Claude Code | Huy | `test_dns_filter.py` (30/30 chặn, 0 chặn nhầm), `test_dns_proxy.py` |
| `tools/measure_m4.py`, khung báo cáo M1–M6, PRIVACY, THREATMODEL | Claude Code | Huy, An | `test_measure.py`; số liệu đo do nhóm tự đo |
| Gia cố bảo mật: giới hạn body, rate limit | Claude Code | Nhóm | `test_security_hardening.py` |
| Chỉnh giao diện cho trẻ và phụ huynh, migration `0002` | Claude Code | Nhóm | Đóng vai người dùng trên ảnh chụp; `test_migrations_match_models` |
