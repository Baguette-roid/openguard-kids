# Khai báo sử dụng AI

| Phần | Công cụ | Người dùng | Cách kiểm chứng |
| --- | --- | --- | --- |
| Khung dự án (scaffold) | Claude | An | Chạy pytest, đọc lại từng file |
| Giao diện `dashboard/` (template, CSS, JS), `server/app/routers/pages.py`, `demo_data.py`, `tests/test_pages.py` | Claude Code (Fable) | (điền tên) | 26 test pytest xanh; soát ảnh chụp ở 360px và 1280px |
| Kế hoạch `log.md`, `CLAUDE.md`, chọn skill trong `.claude/skills/` | Claude Code (Fable) | (điền tên) | Đối chiếu từng mục với đề bài và `PHAN_CONG.md` |
| Server làn S (auth, enroll, policy, commands/WS, requests, reports, audit, children, crypto, migration, seed, make_certs), nối dashboard, `docs/API_CONTRACT.md`, tests `test_auth.py`/`test_flows.py` | Claude Code (Opus 5.5) | An | 55 test pytest xanh; chạy uvicorn qua TLS với CSDL seed, đăng nhập và mở mọi trang bằng httpx; đọc lại diff |
| Agent lõi làn A: `limits.py`, `clock.py`, `screentime.py`, `schedule.py`, `appcontrol.py`, `cache.py`, `events.py` (A1–A6, A10) | Claude Code (Opus 5.5, agent con) | Duy | `tests/test_limits.py` (thời gian giả), `tests/test_appcontrol_cache.py` (tệp tạm đổi tên vẫn khớp SHA-256); đọc lại diff |
| DNS làn N: `dns_filter.py`, `dns_proxy.py`, `data/categories.csv`, `data/test_domains.csv` (N1–N7) | Claude Code (Opus 5.5, agent con) | Huy | `tests/test_dns_filter.py` (bộ 60 miền: 30/30 chặn, 0 chặn nhầm), `tests/test_dns_proxy.py` (upstream giả cục bộ, UDP/TCP thật trên 127.0.0.1); chưa kiểm từng miền còn sống |
| `tools/measure_m4.py`, khung `docs/BaoCaoKyThuatMang.md`, `docs/FAILOVER.md`, PRIVACY "Dành cho em", THREATMODEL + ASVS (N8, D1, khung N9/D4) | Claude Code (Opus 5.5, agent con) | Huy, An | `tests/test_measure.py`, `measure_m4.py --help`; số liệu đo thật do người điền |
| Agent làn A: `sync_client.py`, `service.py`, `localapi.py`, `tray/ui.py`, `__main__.py`, `install.ps1`, `uninstall.ps1` (A7–A9) | Claude Code (Opus 5.5, agent con) | Duy | `tests/test_sync.py` chạy với server thật qua TestClient (enroll, chính sách bị sửa bị từ chối, không trùng sự kiện, lệnh khẩn, wipe, fail-open, ghim cert, gỡ cài đặt chỉ cho đúng phụ huynh); chạy thử `Agent.run`; tray và script cài chưa thử trên máy sạch |
