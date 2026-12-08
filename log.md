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

## Hiện trạng (cập nhật 2026-11-24)

- Git: đã có repo, 2 commit trên `main`, đã đẩy lên `origin`. Chưa tạo nhánh `an/…`, `duy/…`, `huy/…`. `.claude/` và `CLAUDE.md` bị `.gitignore` nên bạn cùng nhóm không nhận được luật agent/skill.
- `pytest`: 26 xanh.
- Server: `/heartbeat`, `/events` có khung; `auth`, `enroll`, `policy`, `commands`, `reports`, `audit` mỗi file 9 dòng (rỗng). Token thiết bị vẫn là `dev-<id>` giả. `security.py` đã có Argon2, mã ghép đôi, ký/kiểm HMAC — chưa ai gọi.
- Dashboard: 10 trang chạy bằng `demo_data.py`, form trỏ `/preview-save`.
- Agent: mọi module 5–26 dòng, gần như rỗng. `data/categories.csv` vẫn 3 mục.
- `docs/API_CONTRACT.md` mới là bảng tên endpoint, chưa có request/response.

## Thứ tự đề xuất (2026-11-24)

Đường găng: hợp đồng API → đăng nhập → ghép đôi/token → chính sách. Mọi thứ khác (nối dashboard, sync agent, lệnh khẩn) đứng sau 4 bước này. Phần logic thuần của agent và DNS không cần server nên làm song song.

1. **0.3** Chốt hợp đồng API (nhỏ, chỉ tài liệu + có thể chỉnh `schemas.py`) — gỡ chặn cả 3 làn.
2. **S1** Đăng nhập + phiên + CSRF — mở khóa việc nối U2–U6 và kiểm tra quyền sở hữu.
3. **S2** Ghép đôi + token thiết bị — bỏ token giả `dev-<id>`.
4. **S3** Chính sách ký HMAC + audit — lúc này agent có thứ để đồng bộ.
5. Song song (không phụ thuộc server): **N2 → N3** (bộ lọc + 200 miền, có test tỉ lệ chặn — chỉ tiêu chấm điểm rõ ràng), **A1 → A2** (đếm giờ, lịch — logic thuần, test dễ).
6. Sau đó: S5, S4, A6/A7, rồi nối dashboard U2→U6.

## Chia làn (theo `docs/PHAN_CONG.md`)

| Làn | Chủ | Phạm vi | Thư mục |
| --- | --- | --- | --- |
| **S** | An | Server, bảo mật, dashboard, PRIVACY/THREATMODEL | `server/`, `dashboard/`, `docs/` |
| **A** | Duy | Agent lõi: service, đếm giờ, lịch, app control, cache, sync, tray | `agent/ogk_agent/` (trừ DNS) |
| **N** | Huy | DNS proxy, danh mục, SafeSearch, DoH, đo đạc, báo cáo M1–M4 | `agent/ogk_agent/dns_*.py`, `data/`, `tests/` |

Ba làn chạy song song được sau Mốc 0. Điểm phụ thuộc chéo duy nhất là `shared/schemas.py`.

## Mốc 0 — Nền (làm trước, mọi làn cần)

- [ ] **0.1** `git init`, commit khung hiện tại, tạo nhánh theo quy ước `an/…`, `duy/…`, `huy/…`. *(2026-11-24: init + commit + push xong; còn thiếu nhánh.)*
- [x] **0.2** Tạo `.venv`, cài `requirements-dev.txt`, chạy `pytest`, ghi kết quả gốc vào Nhật ký. Sửa test đỏ nếu có.
- [x] **0.3** Rà `shared/schemas.py` với mục 4.3 và F3 của đề. Chốt `docs/API_CONTRACT.md` (thêm request/response cho từng endpoint, endpoint yêu cầu của trẻ, refresh token, xóa dữ liệu).
- [x] **0.4** Quyết định fail-open hay fail-closed sau `offline_grace_days` (xem Câu hỏi mở 2), ghi lý do vào `docs/`.

## Mốc 1 — Server lõi (làn S, tuần 1–3)

- [x] **S1** `/auth/login`, `/auth/logout`: Argon2id, ≥ 10 ký tự, khóa 15 phút sau 5 lần sai, rate limit theo IP. Phiên phía server, cookie HttpOnly + Secure + SameSite=Lax, hạn 12 giờ. CSRF cho mọi thao tác ghi.
- [x] **S2** `/enroll/code` (8 ký tự, hạn 10 phút, dùng một lần) và `/enroll` → `TokenPair`. Access token 15 phút + refresh, gắn `device_id`, danh sách thu hồi. Thay token giả `dev-<id>` trong `server/app/deps.py`. Băm bí mật thiết bị.
- [x] **S3** `GET /policy` (ký HMAC) và `PUT /policy/{child_id}`: tăng version, ghi audit (ai, lúc nào, IP, giá trị cũ/mới). Kiểm tra quyền sở hữu **trong câu truy vấn** (chống IDOR) cho mọi endpoint có `child_id`/`device_id`.
- [x] **S4** `/heartbeat` trả `policy_version` + lệnh chờ; `/commands/ws` đẩy lock / unlock / add_time dưới 5 giây.
- [x] **S5** `/events`: nhận lô, chống trùng bằng `idem_key`, từ chối `subject` có dạng URL.
- [x] **S6** Yêu cầu của trẻ ("Xin thêm giờ", "Bị chặn nhầm"): tạo, liệt kê, duyệt/từ chối có phản hồi (NT3).
- [x] **S7** `/reports`: thời lượng theo ngày/tuần, top 10 ứng dụng, top 10 tên miền, số lần chặn. `/audit` cho cả phụ huynh và vai trò `child-view` (NT5).
- [x] **S8** Tác vụ xóa dữ liệu quá 90 ngày; "Xóa toàn bộ dữ liệu của con tôi" xóa trên server và phát lệnh xóa bộ đệm agent.
- [ ] **S9** *(2026-11-24: xong script cert, AES-GCM, 3 vai trò; còn agent ghim cert — làn A7)* TLS (CA tự ký cho lab, script tạo cert), AES-GCM cho trường nhạy cảm với khóa từ biến môi trường, 3 vai trò parent / child-view / admin.
- [x] **S10** Migration (Alembic) thay `create_all`, `seed.py` đủ dữ liệu demo (1 phụ huynh, 2 trẻ, 2 thiết bị, sự kiện 7 ngày).

## Mốc 2 — Agent lõi (làn A, tuần 1–4)

- [x] **A1** `screentime.py`: đếm bằng đồng hồ đơn điệu, bỏ qua khi khóa máy hoặc idle > 5 phút, quota ngày thường/cuối tuần. Test: quota 3 phút khóa đúng hạn.
- [x] **A2** `schedule.py`: ma trận 7×48, ngoài khung thì khóa trong 5 giây.
- [x] **A3** Cảnh báo 10/5/1 phút + ân hạn 60 giây, sinh sự kiện `quota_warning`, `locked`.
- [x] **A4** `clock.py`: phát hiện chỉnh đồng hồ, đối chiếu `server_ts` mỗi heartbeat. Test: lùi 3 giờ thì quota không tăng và có sự kiện.
- [x] **A5** `appcontrol.py`: đối chiếu tên tiến trình + SHA-256 tệp thực thi (đổi tên `notepad.exe` → `game.exe` vẫn nhận ra), kết thúc tiến trình, mở cửa sổ lý do (NT4).
- [x] **A6** `cache.py`: SQLite trong ProgramData (ACL chỉ SYSTEM/Administrators ghi), lưu chính sách gần nhất + hàng đợi sự kiện.
- [x] **A7** `sync_client.py`: enroll, heartbeat 60 giây, kiểm chữ ký HMAC và từ chối chính sách bị sửa, đẩy lô sự kiện có `idem_key`, WebSocket nhận lệnh, cert pinning, chế độ offline.
- [ ] **A8** *(2026-11-25: code + `install.ps1`/`uninstall.ps1` xong, chưa cài thử trên máy Windows sạch với quyền admin)* `service.py`: Windows Service (pywin32), Service Recovery Options, script cài/gỡ. Gỡ hợp pháp bằng mật khẩu phụ huynh, có ghi sự kiện.
- [ ] **A9** *(2026-11-25: code xong, chưa thử giao diện tray/khóa phiên trên máy thật)* `tray/ui.py`: biểu tượng khay luôn hiện, thông báo khi khởi động, đồng hồ còn lại, "Xin thêm giờ", "Em nghĩ trang này bị chặn nhầm", màn hình "Ứng dụng này ghi nhận gì về em". Không hiện được biểu tượng thì agent tự dừng. Kênh tray ↔ service: HTTP 127.0.0.1 có token cục bộ.
- [x] **A10** (nên có) Ngân sách theo nhóm ứng dụng: hai bộ đếm độc lập.

## Mốc 3 — DNS & mạng (làn N, tuần 1–5)

- [x] **N1** `dns_proxy.py`: lắng nghe 127.0.0.1:53 (UDP + TCP) bằng `dnslib`, chuyển tiếp upstream, gọi `decide()`. Trang bị chặn trả về địa chỉ trang giải thích cục bộ, không giả lỗi mạng.
- [x] **N2** `dns_filter.py`: thêm tra danh mục (6 nhóm) + chính sách mặc định 6–11 tuổi. Giữ thứ tự ưu tiên: miễn chặn vĩnh viễn > cho phép > chặn.
- [x] **N3** `data/categories.csv` ≥ 200 mục, chỉ miền công khai an toàn. Bộ kiểm thử 60 miền theo phụ lục đề (20 giáo dục, 10 giải trí, 8 MXH, 7 trò chơi, 5 DoH, 10 mô phỏng). Test: chặn ≥ 95%/50, 0 dương tính giả/20 giáo dục.
- [x] **N4** SafeSearch bằng bản ghi DNS (Google → `forcesafesearch.google.com`, Bing → `strict.bing.com`, YouTube restrict). Mở rộng `ALWAYS_ALLOW_DOMAINS` (cổng trường học, 111, cứu hộ).
- [x] **N5** (nên có) DoH: chặn điểm cuối phổ biến, NXDOMAIN cho `use-application-dns.net`, hướng dẫn chính sách trình duyệt.
- [x] **N6** (nên có) *(2026-11-25: chọn "nêu rõ giới hạn" trong docstring `dns_proxy.py` + M3, không chuyển hướng cổng 53)* Chống đổi DNS thủ công: chuyển hướng cổng 53 hoặc nêu rõ giới hạn.
- [x] **N7** Ghi sự kiện `domain_query` / `blocked_domain` với `subject` là tên miền cấp hai.
- [x] **N8** Script đo M4: CPU/RAM agent, độ trễ DNS p50/p95 có/không agent, độ trễ áp chính sách, ≥ 30 mẫu, xuất CSV.
- [ ] **N9** *(2026-11-25: khung `docs/BaoCaoKyThuatMang.md` xong, còn phần người đo)* **(người)** Chạy N8 trên máy thật, chụp Wireshark cho M1, thử 7+ đường vòng cho M3. AI soạn khung `docs/BaoCaoKyThuatMang` với bảng M2 và chỗ điền số liệu.

## Mốc 4 — Giao diện (làn S, tuần 4) — dùng skill UI/UX

Trước khi code: đọc `.claude/skills/frontend-design/SKILL.md`, tra `ui-ux-pro-max`, chốt token (4–6 màu, font có dấu tiếng Việt tự host, thang chữ, khoảng cách) vào `dashboard/static/style.css`. Không CDN. Biểu đồ vẽ bằng SVG/CSS phía server, không thêm thư viện.

**Trạng thái 2026-11-24:** U2–U6 đã nối API thật, `demo_data.py` đã xóa. (Ghi chú cũ 2026-11-11: U1–U6 đã có giao diện chạy bằng dữ liệu mẫu (`server/app/demo_data.py`), mọi form trỏ về `/preview-save` và không lưu gì. Mỗi task U chỉ tích khi đã nối API thật: thay `demo.*` trong `server/app/routers/pages.py` bằng truy vấn, thay `action` của form bằng endpoint có CSRF, thêm kiểm tra đăng nhập và quyền sở hữu cho `?child=`. Còn thiếu: xuất CSV (U7), rà bằng `web-design-guidelines`, chế độ tối.)

- [x] **U1** Hệ thống thiết kế: token CSS, `base.html` có điều hướng mobile-first, hai giọng — phụ huynh (gọn, rõ số liệu) và trẻ (chữ to, câu ngắn, hình minh họa). Tương phản ≥ 4.5:1, vùng chạm ≥ 44px.
- [x] **U2** Đăng nhập + ghép đôi thiết bị (hiện mã 8 ký tự, đếm ngược 10 phút, ghi nhận đồng ý của cha mẹ).
- [x] **U3** Tổng quan phụ huynh: thời lượng theo ngày/tuần, top 10 ứng dụng, top 10 tên miền, số lần chặn, yêu cầu đang chờ. Nút khẩn: khóa ngay, mở khóa, +15 phút.
- [x] **U4** Cấu hình: quota ngày thường/cuối tuần, lưới lịch 7×48 dùng được bằng ngón tay, danh sách ứng dụng/miền, hành động theo danh mục.
- [x] **U5** Duyệt yêu cầu của trẻ, nhật ký thay đổi luật, "Xóa toàn bộ dữ liệu của con tôi" (có xác nhận).
- [x] **U6** Màn hình trẻ: "Hôm nay em đã dùng gì" (cùng dữ liệu với phụ huynh), "Ứng dụng này ghi nhận gì về em", nhật ký luật bố mẹ đã đổi, trang "Vì sao trang này bị chặn" kèm nút báo chặn nhầm.
- [ ] **U7** *(2026-11-24: đã có xuất CSV; chưa rà web-design-guidelines, chưa thử lại 360px sau khi nối dữ liệu thật)* Rà bằng `web-design-guidelines` + thử ở bề rộng 360px. (nên có) Xuất báo cáo tuần CSV.

## Mốc 5 — Tài liệu, kiểm thử, nộp (tuần 5–6)

- [x] **D1** `docs/PRIVACY.md`: thêm bản "Dành cho em". `docs/THREATMODEL.md`: điền cột rủi ro còn lại, thêm checklist ASVS.
- [ ] **D2** ≥ 15 unit test và 5 kịch bản tích hợp (enroll → policy → chặn; offline rồi đồng bộ không trùng; lệnh khẩn; chính sách bị sửa bị từ chối; xóa dữ liệu).
- [ ] **D3** `README.md`: cài trên máy Windows sạch trong 15 phút, tài khoản demo, hướng dẫn cài service.
- [ ] **D4** *(2026-11-25: `docs/FAILOVER.md` mô tả cơ chế xong, còn đo thực tế)* M5 (mất mạng, server chết, agent bị kill) và M6 (đồng bộ thời gian): AI viết mô tả cơ chế; **(người)** đo thời gian phục hồi thực tế.
- [ ] **D5** **(người)** `docs/BaoCao.docx` 20–30 trang có tự đánh giá % đóng góp, `demo/video.mp4` 5–7 phút, ảnh chụp kết quả test.

## Câu hỏi mở

0. (An, 2026-11-24) Mới: agent (Duy) cần biết — chỉ phát `app_stop` cho ứng dụng ở cửa sổ trước (nếu không, báo cáo cộng trùng thời lượng); xử lý lệnh `wipe`; dùng `/enroll/refresh` khi access hết hạn 15 phút; refresh token hiện không có hạn, chỉ bị hủy khi gỡ thiết bị. Xem `docs/API_CONTRACT.md`.

4. (2026-11-25) Phụ lục đề ghi "chặn ≥ 95% trong bộ 50 tên miền" nhưng các nhóm cộng lại 60 (20 giáo dục + 10 giải trí + 8 MXH + 7 trò chơi + 5 DoH + 10 mô phỏng). Nhóm chốt: giải trí phù hợp lứa tuổi mặc định **cho phép**; tỉ lệ chặn tính trên 30 miền cần chặn, chặn nhầm tính trên 30 miền giáo dục + giải trí. Ghi rõ trong báo cáo.

1. Đề ghi **02 sinh viên/nhóm**, `docs/PHAN_CONG.md` chia cho **3 người** (An, Duy, Huy). Cần xác nhận với giảng viên; kế hoạch này giữ 3 làn.
2. **Đã chốt 2026-11-25: fail-open.** Fail-open hay fail-closed khi mất kết nối quá `offline_grace_days` (mặc định 7)? Đề xuất: fail-open có ghi sự kiện và báo phụ huynh, vì khóa máy vĩnh viễn do server lab chết gây hại cho trẻ nhiều hơn; giữ nguyên lọc DNS từ bộ đệm.
3. **Đã chốt 2026-11-25: giữ `edu.vn`**, thêm `tongdai111.vn`, `moet.gov.vn`, `vnedu.vn`. `ALWAYS_ALLOW_DOMAINS` đang có `edu.vn` (miễn chặn toàn bộ `*.edu.vn`). Có giữ rộng như vậy không, hay liệt kê cổng của trường cụ thể?

## Nhật ký

| Ngày | Task | Kết quả |
| --- | --- | --- |
| 2026-11-11 | Thiết lập | Tạo `CLAUDE.md` (có luật ponytail), `log.md`. Cài skill vào `.claude/skills/`: ponytail @96608e0 (+review, audit, debt), frontend-design (anthropics/skills @2c5958e), ui-ux-pro-max @6ae86f6, web-design-guidelines (vercel-labs/agent-skills @1a2c79d). Chưa chạy thử `search.py` của ui-ux-pro-max. Chưa chạy được pytest (thiếu môi trường). |
| 2026-11-11 | 0.2 | Tạo `.venv`, cài `requirements-dev.txt`. Kết quả gốc: 13 test xanh. |
| 2026-11-11 | U1, khung U2–U6 | Giao diện Jinja2 + CSS thuần, chủ đề "vở ô li" (mực tím, thước kẻ, bút dạ quang), font Be Vietnam Pro + Baloo 2 tự host trong `dashboard/static/fonts/`. 10 trang: `/login`, `/parent` (+ `rules`, `requests`, `audit`, `devices`), `/child` (+ `privacy`, `log`), `/blocked`. Dữ liệu mẫu, chưa nối API. Thêm `tests/test_pages.py`; tổng 26 test xanh. Đã soát bằng ảnh chụp ở 360px và 1280px. |
| 2026-11-24 | Rà hiện trạng | Cập nhật mục Hiện trạng + Thứ tự đề xuất. 26 test xanh. Ghi nhận 0.1 đã init/commit/push, chưa tạo nhánh. Không sửa code. |
| 2026-11-24 | 0.3, S1–S8, S10, U2–U6 (làn S của An) | **Đổi hợp đồng** `shared/schemas.py`: thêm `RefreshRequest`, `RequestKind`, `ChildRequestIn/Out`, `CommandKind.wipe`, `TokenPair.expires_in`; `Event.subject` từ chối ký tự URL; `Policy` kiểm quota 0–1440 và lịch 7×48. `docs/API_CONTRACT.md` viết lại đủ request/response. Server: đăng nhập Argon2id + khóa 5 lần sai + rate limit IP, phiên phía server, CSRF, 3 vai trò, chống IDOR trong truy vấn; ghép đôi + token băm SHA-256 + refresh xoay vòng + gỡ thiết bị; chính sách ký HMAC, tăng version, audit từng thay đổi; lệnh khẩn qua WebSocket + heartbeat dự phòng; yêu cầu của trẻ; báo cáo 7 ngày + CSV; xóa toàn bộ dữ liệu + tự xóa 90 ngày; AES-GCM cho tên trẻ, `policy_key`, IP, lời nhắn (khóa `OGK_DATA_KEY`, thiếu thì không khởi động); `make_certs.py`; Alembic (`0001`) thay `create_all`; `seed.py` 7 ngày dữ liệu. Dashboard nối dữ liệu thật, xóa `demo_data.py`. 55 test xanh; chạy thử thật qua HTTPS với CSDL seed (đã bắt và sửa lỗi 500 khi phụ huynh có 2 con). `ogk.db` cũ không còn tương thích, cần xóa. |
| 2026-11-25 | 0.4, A1–A6, A10, N1–N8, D1 (khung N9, D4) | Chạy 6 agent Opus song song theo giao diện chốt trước. Agent: `limits.py` (quota, lịch, cảnh báo 10/5/1, ân hạn 60 s, ngân sách nhóm), `clock.py` (phát hiện chỉnh đồng hồ), `appcontrol.py` (tên + SHA-256, chỉ đếm cửa sổ trước), `cache.py` + `events.py`; DNS: `dns_filter.py` (6 nhóm, `decide_for`, `second_level`, DoH), `categories.csv` 244 mục, `test_domains.csv` 60 miền (30/30 chặn, 0 chặn nhầm), `dns_proxy.py` (UDP+TCP, SafeSearch, DoH/canary, khử lặp sự kiện, trang chặn 302). `tools/measure_m4.py`; docs PRIVACY "Dành cho em", THREATMODEL + ASVS, `BaoCaoKyThuatMang.md`, `FAILOVER.md`. **Đổi hợp đồng**: thêm `EventType.clock_tamper`. Chốt fail-open, giữ `edu.vn`, giải trí mặc định cho phép; server mặc định thêm chặn trò chơi cho khớp agent. |
| 2026-11-25 | A7 (A8, A9 chờ thử máy thật), tích hợp | `sync_client.py` (enroll, refresh khi 401, kiểm HMAC, lô sự kiện, WS + heartbeat, ghim SPKI, fail-open), `service.py`, `localapi.py`, `tray/ui.py`, `__main__.py`, `install.ps1`/`uninstall.ps1`. Tích hợp: thêm `EventType.agent_status` (thay việc mượn `override_granted`); tray báo pid cửa sổ trước vì service ở session 0 không thấy cửa sổ của trẻ; gỡ cài đặt chỉ chấp nhận phụ huynh của đúng trẻ. 106 test xanh. Lưu ý: chạy 2 pytest cùng lúc sẽ đụng chung `test_ogk.db`. |
| 2026-12-08 | Bảo mật API | Thêm giới hạn body 1 MB (413), rate limit 120 yêu cầu/phút/thiết bị cho endpoint Bearer (429), rate limit đổi mật khẩu 5 lần/15 phút/tài khoản. Không đổi `shared/schemas.py`; `API_CONTRACT.md` thêm mục giới hạn chung. 126 test xanh. |
| 2026-12-08 | Chỉnh UX dashboard | Đóng vai trẻ lớp 2 và phụ huynh trên ảnh chụp thật. Trẻ: xin thêm giờ bằng 3 nút có hình (thay danh sách chọn), ẩn nút khi đang chờ; tên ứng dụng bỏ `.exe`; gộp "Ứng dụng" và "Trang web"; ẩn mục trống; trang "Máy ghi gì" và trang chặn rút gọn; tab có icon. Phụ huynh: chỉ hiện nút Khóa hoặc Mở khóa theo trạng thái; trang Luật bỏ thuật ngữ, SHA-256 đưa vào "Nâng cao"; trang Thiết bị bỏ "phiên bản luật". **Sửa lỗi**: giờ yêu cầu và giờ liên lạc của thiết bị hiện UTC (lệch 7 giờ); migration thiếu cột `devices.refresh_expires_at` làm `seed.py` hỏng trên CSDL mới (thêm `0002` + test so schema). 128 test xanh. |
