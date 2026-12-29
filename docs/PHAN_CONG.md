# Phân công — OpenGuard Kids (3 thành viên)

## Vai trò

| Người | Phụ trách chính | Thư mục |
| --- | --- | --- |
| **Nguyễn Tuấn An** (trưởng nhóm, tích hợp) | Server FastAPI, xác thực/phân quyền/audit, ký chính sách, WebSocket, Dashboard phụ huynh + màn hình minh bạch cho trẻ, PRIVACY.md, THREATMODEL.md | `server/`, `dashboard/`, `docs/` |
| **Phạm Viết Huy**   | Agent lõi: Windows Service, đếm giờ, lịch tuần, chống chỉnh đồng hồ, kiểm soát ứng dụng (SHA-256), cache + hàng đợi sự kiện offline, đồng bộ heartbeat, Tray UI. Quay video demo cùng Duy | `agent/ogk_agent/` (trừ DNS) |
| **Lâm Bảo Duy**  | DNS proxy 127.0.0.1:53, danh mục tên miền (≥200 mục), SafeSearch, đối phó DoH, đo hiệu năng, Báo cáo kỹ thuật mạng M1–M6, bộ kiểm thử mạng. Viết báo cáo chính `BaoCao.docx`, quay video demo cùng Huy (dựng bằng Claude Code, xem `AI_USAGE.md`) | `agent/ogk_agent/dns_*.py`, `data/`, `tests/`, `docs/BaoCaoKyThuatMang` `docs/BaoCao.docx`, `demo/` |

## Chia theo chức năng

| Mục | An | Huy | Duy |
| --- | --- | --- | --- |
| F1 Thời gian | UI cấu hình quota/lịch | Counter, lịch, cảnh báo 10/5/1 phút, chống lùi đồng hồ | — |
| F2 Lọc | UI danh sách/danh mục | Kiểm soát app + cửa sổ lý do | DNS proxy, phân loại, SafeSearch, DoH |
| F3 Báo cáo | Reports API, dashboard, PRIVACY.md, xóa dữ liệu 90 ngày | Sinh sự kiện đúng lược đồ | domain_query/blocked_domain |
| F4 Điều khiển | Policy versioning + HMAC, audit, lệnh khẩn WS | Nhận lệnh, verify policy, offline mode | — |
| F5 Bảo mật | Argon2id, session, CSRF, IDOR, TLS, AES-GCM, STRIDE | Cert pinning, ACL ProgramData | Rà soát bypass (M3) |
| Báo cáo M1–M6 | M5, M6 (cùng Huy) | M5, M6 | M1, M2, M3, M4 |

## Tuần

| Tuần | An | Huy | Duy |
| --- | --- | --- | --- |
| 1 | Chốt `API_CONTRACT.md`, auth + enroll | Service skeleton, counter, lịch | DNS proxy cơ bản + `decide()` |
| 2 | Policy + HMAC + audit | Appcontrol (hash), cache SQLite | Danh mục ≥200 mục, SafeSearch |
| 3 | Heartbeat/WS lệnh khẩn, events | Sync client, offline queue, clock | DoH/canary, ghi sự kiện DNS |
| 4 | Dashboard + reports + màn hình trẻ | Tray UI, cảnh báo/ân hạn | Đo hiệu năng M4, thử bypass M3 |
| 5 | Bảo mật, THREATMODEL, PRIVACY | Chịu lỗi M5, tích hợp | M1, M2, wireshark, 5 kịch bản tích hợp |
| 6 | README (Duy, Huy: video demo, BaoCao.docx) | Sửa lỗi, AI_USAGE | Hoàn thiện M1–M6, tests ≥15 unit |

## Quy ước

- Nhánh `main` bảo vệ; mỗi người một nhánh `an/…`, `huy/…`, `duy/…`, merge qua PR, người còn lại review.
- Mọi sự kiện/chính sách đi qua `shared/schemas.py`; muốn đổi phải báo cả nhóm.
- Chỉ dùng tên miền kiểm thử công khai, an toàn (xem đề: phạt 10 điểm).
- Mỗi người tự ghi vào `AI_USAGE.md` phần mình dùng AI.
- Chạy test: `pip install -r requirements-dev.txt && pytest`.
