# log.md — Kế hoạch làm việc & nhật ký (OpenGuard Kids)

Lập ngày 2026-11-11. File này là hàng đợi công việc cho model Fable. Đề bài: `../QuanLyMayTinhTreEm.docx`. Quy tắc làm việc: `CLAUDE.md`.

## Cách dùng

1. Làm task **đầu tiên chưa tích** trong làn đang được giao (hoặc theo thứ tự mốc nếu không ai chỉ định làn).
2. Một task = một thay đổi nhỏ, có test, `pytest` xanh. Tích `[x]`, thêm một dòng vào **Nhật ký** ở cuối file và một dòng vào `docs/AI_USAGE.md`.
3. Task ghi **(người)** là việc AI không làm thay được: đo trên máy thật, chụp Wireshark, quay video, vấn đáp. AI chỉ chuẩn bị script và khung tài liệu.
4. Gặp điều phải quyết định thì ghi vào **Câu hỏi mở**, làm tiếp task không phụ thuộc.

## Hiện trạng (2026-11-11)

- Mới có khung (scaffold). `shared/schemas.py` và `server/app/models.py` (9 bảng) đã đủ hình dạng. `/heartbeat` và `/events` có khung; các router còn lại, toàn bộ agent, dashboard đều là TODO.
- `dashboard/`: chỉ có `base.html` rỗng và 1 dòng CSS.
- `data/categories.csv`: 3 mục (cần ≥ 200).
- Tests: 2 file (`test_agent.py`, `test_server.py`). **Chưa chạy được**: máy chưa cài `pytest`, chưa có `.venv`.
- Chưa phải git repo.

## Chia làn (theo `docs/PHAN_CONG.md`)

| Làn | Chủ | Phạm vi | Thư mục |
| --- | --- | --- | --- |
| **S** | An | Server, bảo mật, dashboard, PRIVACY/THREATMODEL | `server/`, `dashboard/`, `docs/` |
| **A** | Phạm Viết Huy | Agent lõi: service, đếm giờ, lịch, app control, cache, sync, tray | `agent/ogk_agent/` (trừ DNS) |
| **N** | Huy | DNS proxy, danh mục, SafeSearch, DoH, đo đạc, báo cáo M1–M4 | `agent/ogk_agent/dns_*.py`, `data/`, `tests/` |

Ba làn chạy song song được sau Mốc 0. Điểm phụ thuộc chéo duy nhất là `shared/schemas.py`.

## Mốc 0 — Nền (làm trước, mọi làn cần)

- [ ] **0.1** `git init`, commit khung hiện tại, tạo nhánh theo quy ước `an/…`, `duy/…`, `huy/…`.
- [x] **0.2** Tạo `.venv`, cài `requirements-dev.txt`, chạy `pytest`, ghi kết quả gốc vào Nhật ký. Sửa test đỏ nếu có.
- [ ] **0.3** Rà `shared/schemas.py` với mục 4.3 và F3 của đề. Chốt `docs/API_CONTRACT.md` (thêm request/response cho từng endpoint, endpoint yêu cầu của trẻ, refresh token, xóa dữ liệu).
- [ ] **0.4** Quyết định fail-open hay fail-closed sau `offline_grace_days` (xem Câu hỏi mở 2), ghi lý do vào `docs/`.

## Mốc 1 — Server lõi (làn S, tuần 1–3)

- [ ] **S1** `/auth/login`, `/auth/logout`: Argon2id, ≥ 10 ký tự, khóa 15 phút sau 5 lần sai, rate limit theo IP. Phiên phía server, cookie HttpOnly + Secure + SameSite=Lax, hạn 12 giờ. CSRF cho mọi thao tác ghi.
- [ ] **S2** `/enroll/code` (8 ký tự, hạn 10 phút, dùng một lần) và `/enroll` → `TokenPair`. Access token 15 phút + refresh, gắn `device_id`, danh sách thu hồi. Thay token giả `dev-<id>` trong `server/app/deps.py`. Băm bí mật thiết bị.
- [ ] **S3** `GET /policy` (ký HMAC) và `PUT /policy/{child_id}`: tăng version, ghi audit (ai, lúc nào, IP, giá trị cũ/mới). Kiểm tra quyền sở hữu **trong câu truy vấn** (chống IDOR) cho mọi endpoint có `child_id`/`device_id`.
- [ ] **S4** `/heartbeat` trả `policy_version` + lệnh chờ; `/commands/ws` đẩy lock / unlock / add_time dưới 5 giây.
- [ ] **S5** `/events`: nhận lô, chống trùng bằng `idem_key`, từ chối `subject` có dạng URL.
- [ ] **S6** Yêu cầu của trẻ ("Xin thêm giờ", "Bị chặn nhầm"): tạo, liệt kê, duyệt/từ chối có phản hồi (NT3).
- [ ] **S7** `/reports`: thời lượng theo ngày/tuần, top 10 ứng dụng, top 10 tên miền, số lần chặn. `/audit` cho cả phụ huynh và vai trò `child-view` (NT5).
- [ ] **S8** Tác vụ xóa dữ liệu quá 90 ngày; "Xóa toàn bộ dữ liệu của con tôi" xóa trên server và phát lệnh xóa bộ đệm agent.
- [ ] **S9** TLS (CA tự ký cho lab, script tạo cert), AES-GCM cho trường nhạy cảm với khóa từ biến môi trường, 3 vai trò parent / child-view / admin.
- [ ] **S10** Migration (Alembic) thay `create_all`, `seed.py` đủ dữ liệu demo (1 phụ huynh, 2 trẻ, 2 thiết bị, sự kiện 7 ngày).

## Mốc 2 — Agent lõi (làn A, tuần 1–4)

- [x] **A1** `screentime.py`: đếm bằng đồng hồ đơn điệu, bỏ qua khi khóa máy hoặc idle > 5 phút, quota ngày thường/cuối tuần. Test: quota 3 phút khóa đúng hạn.
- [x] **A2** `schedule.py`: ma trận 7×48, ngoài khung thì khóa trong 5 giây.
- [x] **A3** Cảnh báo 10/5/1 phút + ân hạn 60 giây, sinh sự kiện `quota_warning`, `locked`.
- [x] **A4** `clock.py`: phát hiện chỉnh đồng hồ, đối chiếu `server_ts` mỗi heartbeat. Test: lùi 3 giờ thì quota không tăng và có sự kiện.
- [x] **A5** `appcontrol.py`: đối chiếu tên tiến trình + SHA-256 tệp thực thi (đổi tên `notepad.exe` → `game.exe` vẫn nhận ra), kết thúc tiến trình, mở cửa sổ lý do (NT4).
- [x] **A6** `cache.py`: SQLite trong ProgramData (ACL chỉ SYSTEM/Administrators ghi), lưu chính sách gần nhất + hàng đợi sự kiện.
- [x] **A7** `sync_client.py`: enroll, heartbeat 60 giây, kiểm chữ ký HMAC và từ chối chính sách bị sửa, đẩy lô sự kiện có `idem_key`, WebSocket nhận lệnh, cert pinning, chế độ offline.
- [x] **A8** `service.py`: Windows Service (pywin32), Service Recovery Options, script cài/gỡ. Gỡ hợp pháp bằng mật khẩu phụ huynh, có ghi sự kiện.
- [x] **A9** `tray/ui.py`: biểu tượng khay luôn hiện, thông báo khi khởi động, đồng hồ còn lại, "Xin thêm giờ", "Em nghĩ trang này bị chặn nhầm", màn hình "Ứng dụng này ghi nhận gì về em". Không hiện được biểu tượng thì agent tự dừng. Kênh tray ↔ service: HTTP 127.0.0.1 có token cục bộ.
- [x] **A10** (nên có) Ngân sách theo nhóm ứng dụng: hai bộ đếm độc lập.

## Mốc 3 — DNS & mạng (làn N, tuần 1–5)

- [ ] **N1** `dns_proxy.py`: lắng nghe 127.0.0.1:53 (UDP + TCP) bằng `dnslib`, chuyển tiếp upstream, gọi `decide()`. Trang bị chặn trả về địa chỉ trang giải thích cục bộ, không giả lỗi mạng.
- [ ] **N2** `dns_filter.py`: thêm tra danh mục (6 nhóm) + chính sách mặc định 6–11 tuổi. Giữ thứ tự ưu tiên: miễn chặn vĩnh viễn > cho phép > chặn.
- [ ] **N3** `data/categories.csv` ≥ 200 mục, chỉ miền công khai an toàn. Bộ kiểm thử 60 miền theo phụ lục đề (20 giáo dục, 10 giải trí, 8 MXH, 7 trò chơi, 5 DoH, 10 mô phỏng). Test: chặn ≥ 95%/50, 0 dương tính giả/20 giáo dục.
- [ ] **N4** SafeSearch bằng bản ghi DNS (Google → `forcesafesearch.google.com`, Bing → `strict.bing.com`, YouTube restrict). Mở rộng `ALWAYS_ALLOW_DOMAINS` (cổng trường học, 111, cứu hộ).
- [ ] **N5** (nên có) DoH: chặn điểm cuối phổ biến, NXDOMAIN cho `use-application-dns.net`, hướng dẫn chính sách trình duyệt.
- [ ] **N6** (nên có) Chống đổi DNS thủ công: chuyển hướng cổng 53 hoặc nêu rõ giới hạn.
- [ ] **N7** Ghi sự kiện `domain_query` / `blocked_domain` với `subject` là tên miền cấp hai.
- [ ] **N8** Script đo M4: CPU/RAM agent, độ trễ DNS p50/p95 có/không agent, độ trễ áp chính sách, ≥ 30 mẫu, xuất CSV.
- [ ] **N9** **(người)** Chạy N8 trên máy thật, chụp Wireshark cho M1, thử 7+ đường vòng cho M3. AI soạn khung `docs/BaoCaoKyThuatMang` với bảng M2 và chỗ điền số liệu.

## Mốc 4 — Giao diện (làn S, tuần 4) — dùng skill UI/UX

Trước khi code: đọc `.claude/skills/frontend-design/SKILL.md`, tra `ui-ux-pro-max`, chốt token (4–6 màu, font có dấu tiếng Việt tự host, thang chữ, khoảng cách) vào `dashboard/static/style.css`. Không CDN. Biểu đồ vẽ bằng SVG/CSS phía server, không thêm thư viện.

**Trạng thái 2026-11-11:** U1–U6 đã có giao diện chạy bằng dữ liệu mẫu (`server/app/demo_data.py`), mọi form trỏ về `/preview-save` và không lưu gì. Mỗi task U chỉ tích khi đã nối API thật: thay `demo.*` trong `server/app/routers/pages.py` bằng truy vấn, thay `action` của form bằng endpoint có CSRF, thêm kiểm tra đăng nhập và quyền sở hữu cho `?child=`. Còn thiếu: xuất CSV (U7), rà bằng `web-design-guidelines`, chế độ tối.

- [x] **U1** Hệ thống thiết kế: token CSS, `base.html` có điều hướng mobile-first, hai giọng — phụ huynh (gọn, rõ số liệu) và trẻ (chữ to, câu ngắn, hình minh họa). Tương phản ≥ 4.5:1, vùng chạm ≥ 44px.
- [ ] **U2** Đăng nhập + ghép đôi thiết bị (hiện mã 8 ký tự, đếm ngược 10 phút, ghi nhận đồng ý của cha mẹ).
- [ ] **U3** Tổng quan phụ huynh: thời lượng theo ngày/tuần, top 10 ứng dụng, top 10 tên miền, số lần chặn, yêu cầu đang chờ. Nút khẩn: khóa ngay, mở khóa, +15 phút.
- [ ] **U4** Cấu hình: quota ngày thường/cuối tuần, lưới lịch 7×48 dùng được bằng ngón tay, danh sách ứng dụng/miền, hành động theo danh mục.
- [ ] **U5** Duyệt yêu cầu của trẻ, nhật ký thay đổi luật, "Xóa toàn bộ dữ liệu của con tôi" (có xác nhận).
- [ ] **U6** Màn hình trẻ: "Hôm nay em đã dùng gì" (cùng dữ liệu với phụ huynh), "Ứng dụng này ghi nhận gì về em", nhật ký luật bố mẹ đã đổi, trang "Vì sao trang này bị chặn" kèm nút báo chặn nhầm.
- [ ] **U7** Rà bằng `web-design-guidelines` + thử ở bề rộng 360px. (nên có) Xuất báo cáo tuần CSV.

## Mốc 5 — Tài liệu, kiểm thử, nộp (tuần 5–6)

- [ ] **D1** `docs/PRIVACY.md`: thêm bản "Dành cho em". `docs/THREATMODEL.md`: điền cột rủi ro còn lại, thêm checklist ASVS.
- [ ] **D2** ≥ 15 unit test và 5 kịch bản tích hợp (enroll → policy → chặn; offline rồi đồng bộ không trùng; lệnh khẩn; chính sách bị sửa bị từ chối; xóa dữ liệu).
- [ ] **D3** `README.md`: cài trên máy Windows sạch trong 15 phút, tài khoản demo, hướng dẫn cài service.
- [ ] **D4** M5 (mất mạng, server chết, agent bị kill) và M6 (đồng bộ thời gian): AI viết mô tả cơ chế; **(người)** đo thời gian phục hồi thực tế.
- [ ] **D5** **(người)** `docs/BaoCao.docx` 20–30 trang có tự đánh giá % đóng góp, `demo/video.mp4` 5–7 phút, ảnh chụp kết quả test.

## Câu hỏi mở

1. Đề ghi **02 sinh viên/nhóm**, `docs/PHAN_CONG.md` chia cho **3 người** (An, Duy, Huy). Cần xác nhận với giảng viên; kế hoạch này giữ 3 làn.
2. Fail-open hay fail-closed khi mất kết nối quá `offline_grace_days` (mặc định 7)? Đề xuất: fail-open có ghi sự kiện và báo phụ huynh, vì khóa máy vĩnh viễn do server lab chết gây hại cho trẻ nhiều hơn; giữ nguyên lọc DNS từ bộ đệm.
3. `ALWAYS_ALLOW_DOMAINS` đang có `edu.vn` (miễn chặn toàn bộ `*.edu.vn`). Có giữ rộng như vậy không, hay liệt kê cổng của trường cụ thể?

## Nhật ký

| Ngày | Task | Kết quả |
| --- | --- | --- |
| 2026-11-11 | Thiết lập | Tạo `CLAUDE.md` (có luật ponytail), `log.md`. Cài skill vào `.claude/skills/`: ponytail @96608e0 (+review, audit, debt), frontend-design (anthropics/skills @2c5958e), ui-ux-pro-max @6ae86f6, web-design-guidelines (vercel-labs/agent-skills @1a2c79d). Chưa chạy thử `search.py` của ui-ux-pro-max. Chưa chạy được pytest (thiếu môi trường). |
| 2026-11-11 | 0.2 | Tạo `.venv`, cài `requirements-dev.txt`. Kết quả gốc: 13 test xanh. |
| 2026-11-11 | U1, khung U2–U6 | Giao diện Jinja2 + CSS thuần, chủ đề "vở ô li" (mực tím, thước kẻ, bút dạ quang), font Be Vietnam Pro + Baloo 2 tự host trong `dashboard/static/fonts/`. 10 trang: `/login`, `/parent` (+ `rules`, `requests`, `audit`, `devices`), `/child` (+ `privacy`, `log`), `/blocked`. Dữ liệu mẫu, chưa nối API. Thêm `tests/test_pages.py`; tổng 26 test xanh. Đã soát bằng ảnh chụp ở 360px và 1280px. |
| 2026-11-11 | A1–A10, D1/D2 | Hoàn thành toàn bộ Agent lõi (Phạm Viết Huy phụ trách): clock chống lùi giờ, screentime đếm thực + cảnh báo 10/5/1m + ân hạn 60s, schedule 7x48 khóa <5s, appcontrol băm SHA-256 có cache chống đổi tên exe + giải thích NT4, cache SQLite ProgramData phân quyền ACL + hàng đợi sự kiện idem_key + wipe, sync_client heartbeat 60s + verify_policy HMAC + flush events + WebSocket khẩn cấp, service Windows/Standalone Two-Process + IPC 127.0.0.1 token, tray UI NT1/NT3/NT5 ("Xin thêm giờ", "Báo chặn nhầm", minh bạch dữ liệu). Thêm 15 ca kiểm thử trong `tests/test_agent_core.py`; tổng 41/41 test xanh. Soạn báo cáo kỹ thuật `docs/BAO_CAO_AGENT_LOI.md`. |
