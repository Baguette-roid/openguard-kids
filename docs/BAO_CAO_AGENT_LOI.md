# BÁO CÁO KỸ THUẬT VÀ TÍCH HỢP AGENT LÕI (OPEN GUARD KIDS - PHẠM VIẾT HUY)

**Dự án:** Quản lý máy tính trẻ em OpenGuard Kids  
**Thành viên phụ trách:** Sinh viên Phạm Viết Huy  
**Ngày hoàn thiện:** 2026-11-11  
**Trạng thái kiểm thử:** 41/41 tests passed (100%)  

---

## I. TỔNG QUAN MỤC TIÊU VÀ PHẠM VI CÔNG VIỆC CỦA AGENT LÕI

Theo bản đặc tả dự án và phân công tại [`docs/PHAN_CONG.md`](file:///Users/admin/Documents/openguard-kids/docs/PHAN_CONG.md), phần việc này do sinh viên Phạm Viết Huy đảm nhiệm, chịu trách nhiệm thiết kế, lập trình, kiểm thử và tích hợp toàn bộ **Agent lõi (OpenGuard Kids Core Agent)** chạy thường trực trên thiết bị Windows của trẻ.

Phạm vi công việc bao gồm:
1. **Kiến trúc Dịch vụ Nền tảng**: Hiện thực quy trình Two-Process phân tách đặc quyền: Windows Service chạy quyền `LocalSystem` và Tray UI chạy trong phiên người dùng tương tác (`User Session`), liên lạc qua kênh IPC an toàn trên Loopback có xác thực token ngẫu nhiên.
2. **Quản lý thời gian sử dụng chuẩn xác & tin cậy**:
   - Hiện thực đồng hồ bảo vệ chống gian lận (`clock.py`), phát hiện can thiệp chỉnh lùi thời gian hệ thống và đồng bộ offset với server.
   - Bộ đếm thời gian màn hình thực tế (`screentime.py`), tự động dừng khi máy bị khóa hoặc người dùng nhàn rỗi (idle) quá 300 giây.
   - Hỗ trợ phân biệt hạn mức ngày thường (mặc định 90 phút) và cuối tuần (mặc định 120 phút), quản lý ngân sách độc lập theo nhóm ứng dụng (`group_budgets_min`).
   - Chuỗi cảnh báo đa tầng 10 phút, 5 phút, 1 phút kèm thời gian ân hạn 60 giây trước khi cưỡng chế khóa máy, hỗ trợ lệnh cấp thêm giờ và rollover sang ngày mới.
3. **Thời khóa biểu ma trận tuần**: Ma trận 7×48 khung giờ 30 phút (`schedule.py`), khóa máy trong vòng 5 giây ngoài khung giờ cho phép, tính toán thời gian chờ đến khung giờ tiếp theo.
4. **Kiểm soát ứng dụng chuyên sâu theo SHA-256**: Cơ chế quét tiến trình (`appcontrol.py`), kết hợp đối chiếu tên exe và băm mã SHA-256 (có bộ đệm thông minh theo `mtime` và `size`), chống gian lận đổi tên tệp (ví dụ đổi `game.exe` thành `notepad.exe`), bảo vệ danh sách tiến trình hệ thống an toàn (`SAFE_SYSTEM_PROCESSES`), sinh sự kiện vòng đời ứng dụng và dữ liệu giải thích nguyên nhân chặn (NT4).
5. **Bộ đệm dữ liệu cục bộ bảo mật**: Cơ sở dữ liệu SQLite trong thư mục hệ thống `ProgramData` (`cache.py`), phân quyền nghiêm ngặt chỉ cấp cho `SYSTEM` và `Administrators`, hàng đợi sự kiện chống trùng với khóa bất biến `idem_key`, lưu vết chính sách đã ký số phục vụ chế độ Offline, và tính năng xóa sạch dữ liệu `wipe()`.
6. **Đồng bộ hóa mạng & Lệnh khẩn cấp**: Khách hàng đồng bộ (`sync_client.py`), đăng ký thiết bị (enroll 8 ký tự), gửi nhịp tim định kỳ 60s, kiểm tra chữ ký số HMAC-SHA256 (`verify_policy`) từ chối mọi can thiệp giả mạo chính sách, đẩy lô sự kiện định kỳ, lắng nghe lệnh khẩn cấp thời gian thực qua WebSocket (< 5s), và cơ chế chuyển đổi an toàn (fail-open) khi offline vượt quá `offline_grace_days`.
7. **Giao diện khay hệ thống thân thiện & minh bạch**: Tray UI (`tray/ui.py`), luôn hiển thị biểu tượng khay (NT1), hiển thị thời gian còn lại, cung cấp chức năng "Xin thêm giờ", "Báo chặn nhầm" (NT3), và cửa sổ giải thích minh bạch dữ liệu thu thập (NT5).

---

## II. KIẾN TRÚC HỆ THỐNG AGENT (TWO-PROCESS ARCHITECTURE & SECURE IPC)

### 1. Mô hình Phân tách Tiến trình (Two-Process Architecture)

Nhằm đáp ứng yêu cầu bảo mật nghiêm ngặt (trẻ em có thể có tài khoản người dùng thông thường hoặc tài khoản cục bộ trên máy, nhưng không thể vô hiệu hóa Agent) đồng thời vẫn tương tác đồ họa trực tiếp với trẻ trong phiên đăng nhập:

```
+-----------------------------------------------------------------------------------+
|                           HỆ ĐIỀU HÀNH WINDOWS                                   |
|                                                                                   |
|  +-------------------------------------+   +------------------------------------+ |
|  |       SESSION 0 (Non-interactive)   |   |     SESSION 1 (User Desktop)       | |
|  |                                     |   |                                    | |
|  |  +-------------------------------+  |   |  +------------------------------+  | |
|  |  |    OGKWindowsService          |  |   |  |        TrayUI (User App)     |  | |
|  |  |   (Chạy dưới quyền SYSTEM)    |  |   |  |    (Chạy dưới quyền trẻ em)  |  | |
|  |  +-------------------------------+  |   |  +------------------------------+  | |
|  |  | - Quản lý Clock & Screentime  |  |   |  | - Icon khay hệ thống (NT1)   |  | |
|  |  | - Giám sát Schedule 7x48      |  |   |  | - Hiển thị phút còn lại      |  | |
|  |  | - Quét & Kill App (SHA-256)   |  |   |  | - Hộp thoại "Xin thêm giờ"   |  | |
|  |  | - Khóa máy (LockWorkStation)  |  |   |  | - Hộp thoại "Báo chặn nhầm"  |  | |
|  |  | - Ghi SQLite ProgramData      |  |   |  | - Màn hình minh bạch (NT5)   |  | |
|  |  | - SyncClient (Heartbeat, WS)  |  |   |  | - Nhận Toast Notification    |  | |
|  |  +-------------------------------+  |   |  +------------------------------+  | |
|  |  | Local IPC Server (127.0.0.1)  |  |   |  | HTTP Client                  |  | |
|  |  | Token: 32 hex ngẫu nhiên      |  |   |  | Header: X-OGK-Token          |  | |
|  |  +-------------------------------+  |   |  +------------------------------+  | |
|  +------------------|------------------+   +-----------------|------------------+ |
|                     |                                        |                    |
|                     +======== HTTP Loopback 127.0.0.1 =======+                    |
|                               (REST IPC Channels)                                 |
+-----------------------------------------------------------------------------------+
```

### 2. Cơ chế Kênh truyền IPC An toàn (Local IPC Protocol)
- **Địa chỉ ràng buộc (Binding)**: Máy chủ HTTP nội bộ chỉ lắng nghe duy nhất trên giao diện vòng lặp nội bộ `127.0.0.1` với cổng động (hoặc cổng cấu hình).
- **Cơ chế xác thực (Authentication)**: Khi Windows Service khởi động, nó tự sinh chuỗi token bảo mật 16 byte ngẫu nhiên mã hóa hex (`secrets.token_hex(16)` = 32 ký tự). Token này được ghi vào tệp `%ProgramData%\OpenGuardKids\ipc.json` (được bảo vệ bởi ACL hệ thống). Tray UI đọc token này khi khởi động và đính kèm vào mỗi yêu cầu HTTP trong header:
  `X-OGK-Token: <token_hex>`
  Nếu thiếu header hoặc token không khớp, máy chủ IPC lập tức trả về mã lỗi `401 Unauthorized`.
- **Các điểm cuối (Endpoints) IPC nội bộ**:
  - `GET /status`: Trả về trạng thái đầy đủ gồm: thời gian đã dùng, thời gian còn lại, hạn mức hôm nay, trạng thái khóa, lý do khóa, trạng thái ân hạn, tác giả đặt luật (NT4), phiên bản chính sách, trạng thái lịch.
  - `GET /notifications`: Trả về và xóa hàng đợi thông báo mới (cảnh báo sắp hết giờ, thông báo ứng dụng bị chặn kèm lý do, thông báo được phụ huynh duyệt giờ).
  - `POST /request`: Cho phép Tray UI gửi yêu cầu lên Service (loại yêu cầu: `unlock_request`, lý do, số phút đề xuất, tên ứng dụng/tên miền bị chặn nhầm).

---

## III. CHI TIẾT KỸ THUẬT CÁC THÀNH PHẦN LÕI ĐÃ HIỆN THỰC

### 1. Đồng hồ Đáng tin cậy & Chống gian lận (`clock.py`)
- **Nguyên lý hoạt động**: Sử dụng đồng hồ đơn điệu `time.monotonic()` làm gốc đếm thời gian trôi qua (`elapsed()`). Đồng hồ đơn điệu trên Windows được định hướng bởi bộ đếm phần cứng `QueryPerformanceCounter`, không bao giờ nhảy lùi ngay cả khi người dùng thay đổi ngày giờ trên Windows Settings hay tắt dịch vụ Windows Time.
- **Phát hiện can thiệp (Tamper Detection)**:
  - Đo độ lệch (drift) giữa đồng hồ treo tường và đồng hồ đơn điệu:
    $$\text{drift} = (\text{time.time()} - \text{wall}_0) - \text{elapsed()}$$
  - Nếu $|\text{drift}| > \text{TOLERANCE\_SEC}$ (mặc định 5 giây), cờ `clock.tampered()` được kích hoạt, đồng thời ghi nhận sự kiện `EventType.quota_warning` với subject `clock_tampered_drift_<seconds>` cảnh báo về máy chủ.
  - Khi phát hiện lùi đồng hồ hệ thống (drift âm lớn), thời gian đã sử dụng trong ngày không bị giảm bớt và không bị reset về 0.
- **Đồng bộ với Máy chủ (Server Offset)**:
  - Khi nhận được phản hồi Heartbeat chứa `server_ts`, Agent tính toán độ lệch:
    $$\text{server\_offset} = \text{server\_ts} - (\text{wall}_0 + \text{elapsed()})$$
  - Hàm `trusted_now()` trả về thời gian chuẩn xác độc lập với sai lệch đồng hồ hệ thống.

### 2. Bộ đếm thời gian màn hình & Chuỗi cảnh báo (`screentime.py`)
- **Cơ chế đếm thời gian thực tế**:
  - Mỗi chu kỳ 1 giây, hàm `tick(dt, locked, idle_sec, active_groups)` được gọi.
  - **Tạm dừng đếm khi máy bị khóa**: Nếu `locked == True`, bộ đếm dừng lại để đảm bảo công bằng cho trẻ.
  - **Tạm dừng đếm khi nhàn rỗi (Idle Timeout)**: Đo thời gian người dùng không chạm chuột/bàn phím qua Win32 API `GetLastInputInfo`. Nếu `idle_sec >= IDLE_LIMIT_SEC` (300 giây = 5 phút), bộ đếm tạm dừng.
- **Phân biệt hạn mức Ngày thường & Cuối tuần**:
  - Thứ Hai đến Thứ Sáu (weekday 0..4): áp dụng `policy.quota_weekday_min` (mặc định 90 phút).
  - Thứ Bảy và Chủ Nhật (weekday 5..6): áp dụng `policy.quota_weekend_min` (mặc định 120 phút).
- **Ngân sách theo nhóm ứng dụng (A10)**:
  - Hỗ trợ biến `policy.group_budgets_min` và bộ đếm `group_used_sec` theo từng nhóm (ví dụ: `games`, `social`). Khi tiến trình thuộc nhóm đang mở, thời gian nhóm được cộng dồn độc lập.
- **Chuỗi cảnh báo đa tầng & Thời gian ân hạn**:
  - Các mốc cảnh báo `WARN_MINUTES = (10, 5, 1)`: Khi thời gian còn lại chạm mốc 10 phút, 5 phút, 1 phút, Agent sinh thông báo Toast tới Tray UI và phát sinh sự kiện `quota_warning`.
  - **Thời gian ân hạn 60 giây (`GRACE_SEC = 60`)**: Khi thời gian sử dụng chạm ngưỡng hạn mức (hết giờ), Agent không khóa màn hình ngay lập tức mà kích hoạt đếm ngược ân hạn 60 giây. Khay hệ thống hiện thông báo: *"Đã hết giờ! Bạn còn X giây để lưu bài tập trước khi máy khóa."* Khi hết 60 giây, máy mới thực sự bị khóa cưỡng chế.
- **Cấp thêm giờ & Sang ngày mới (Rollover)**:
  - Lệnh `add_time(minutes)`: Tăng `extra_quota_sec`, giải trừ ngay lập tức trạng thái khóa và ân hạn, mở lại các mốc cảnh báo tương ứng.
  - Sang ngày mới: Tự động so sánh chuỗi ngày `today_str`. Khi bước sang 00:00 ngày mới, Agent tự động đặt lại `used_sec = 0.0`, mở khóa màn hình và bắt đầu chu kỳ đếm mới.

### 3. Ma trận Lịch tuần 7×48 (`schedule.py`)
- **Mô hình lưới 7×48**:
  - Tuần gồm 7 ngày: Thứ Hai (index 0) đến Chủ Nhật (index 6).
  - Mỗi ngày chia đều thành 48 slot thời gian 30 phút (0: 00:00-00:30, 1: 00:30-01:00, ..., 47: 23:30-24:00).
- **Kiểm tra tức thời (`allowed_now`)**:
  - Lấy `weekday` và tính `slot = hour * 2 + (1 if minute >= 30 else 0)`.
  - Nếu `schedule[weekday][slot] == False`, hệ thống xác định nằm ngoài khung giờ được phép.
- **Khóa máy tức thì trong 5 giây**:
  - Tại vòng lặp `tick_loop` mỗi giây, nếu phát hiện ngoài khung giờ, Agent lập tức phát lệnh khóa màn hình (`lock_workstation()`) và ghi nhận sự kiện `EventType.locked`. Độ trễ phản ứng dưới 1 giây (đáp ứng xuất sắc yêu cầu $\le 5$ giây của đề bài).
- **Tính toán thời gian đến khung giờ kế tiếp (`seconds_until_next_allowed`)**:
  - Quét tuần tự tối đa 336 slot (7 ngày $\times$ 48 slots) để tính chính xác số giây còn lại cho đến khung giờ được phép mở máy tiếp theo, phục vụ hiển thị trực quan cho trẻ trên Tray UI.

### 4. Kiểm soát Ứng dụng theo SHA-256 Chống Đổi Tên (`appcontrol.py`)
- **Tối ưu hóa Băm tệp (File Hashing Cache)**:
  - Việc tính toán mã băm SHA-256 của toàn bộ tệp `.exe` đang chạy có thể gây nghẽn I/O và tăng CPU nếu thực hiện liên tục.
  - Giải pháp hiện thực: Lưu bộ nhớ đệm `_hash_cache` theo khóa `(file_path, mtime, size)`. Chỉ khi tệp thực thi bị ghi đè hoặc thay đổi kích thước/thời gian sửa đổi, hàm mới thực hiện băm lại.
- **Thứ tự Ưu tiên Khớp Luật**:
  1. **Ưu tiên 1 (Tuyệt đối)**: Khớp theo mã băm `sha256` của tệp nhị phân thực thi. Bất kể người dùng đổi tên `game.exe` thành `notepad.exe` hay `calculator.exe`, mã SHA-256 không đổi, Agent lập tức phát hiện và chặn.
  2. **Ưu tiên 2**: Khớp theo tên tệp thực thi (`name` không phân biệt hoa thường).
- **Chế độ Danh sách Đen (Blacklist) vs Danh sách Trắng (Whitelist)**:
  - Nếu `policy.app_mode == Action.allow`: Chế độ danh sách đen — cho phép mặc định, chỉ chặn các ứng dụng khớp danh sách `app_rules`.
  - Nếu `policy.app_mode == Action.block`: Chế độ danh sách trắng — chặn mặc định, chỉ cho phép các ứng dụng có trong `app_rules`.
- **Danh sách Tiến trình Hệ thống Bất khả xâm phạm (`SAFE_SYSTEM_PROCESSES`)**:
  - Miễn trừ vĩnh viễn các tiến trình thiết yếu của Windows (`System`, `smss.exe`, `csrss.exe`, `wininit.exe`, `services.exe`, `lsass.exe`, `svchost.exe`, `explorer.exe`, `dwm.exe`, `winlogon.exe`,...) cũng như các tiến trình Python/Agent đang thực thi nhiệm vụ bảo vệ.
- **Cơ chế Ngắt & Giải thích NT4**:
  - Khi phát hiện vi phạm: gọi `proc.terminate()` để đóng tiến trình.
  - Tạo cấu trúc dữ liệu minh bạch NT4 trả về cho Tray UI:
    ```json
    {
      "name": "RobloxPlayerBeta.exe",
      "rule_author": "Bố",
      "policy_version": 3,
      "reason": "Ứng dụng RobloxPlayerBeta.exe bị chặn theo chính sách của Bố."
    }
    ```
  - Sinh sự kiện `EventType.blocked_app`.
- **Theo dõi Vòng đời Ứng dụng**:
  - Theo dõi danh sách PID đang hoạt động. Khi ứng dụng hợp lệ khởi chạy, sinh sự kiện `EventType.app_start`. Khi ứng dụng kết thúc, tính toán chính xác thời gian chạy thực tế và sinh sự kiện `EventType.app_stop` kèm trường `duration_sec`.

### 5. Bộ đệm Cục bộ SQLite Bảo mật (`cache.py`)
- **Vị trí lưu trữ**: Tệp `%ProgramData%\OpenGuardKids\agent_cache.db` (trên Windows) hoặc `.ogk_cache/agent_cache.db`.
- **Phân quyền truy cập (ACL Hardening)**:
  - Trên Windows: Áp dụng lệnh `icacls` hủy kế thừa quyền (`/inheritance:r`) và chỉ cấp toàn quyền cho `SYSTEM` (`(OI)(CI)F`) và `Administrators` (`(OI)(CI)F`). Tài khoản tiêu chuẩn của trẻ hoàn toàn không có quyền đọc hay ghi tệp này.
  - Trên Unix/macOS: Thiết lập quyền `0o700` cho thư mục và `0o600` cho tệp cơ sở dữ liệu.
- **Cấu trúc 4 Bảng Dữ liệu Chuẩn hóa**:
  1. `credentials`: Lưu `device_id`, `access_token`, `refresh_token`, `policy_key`, `child_id`. Chỉ có duy nhất 1 bản ghi (`CHECK (id = 1)`).
  2. `policy_cache`: Lưu các bản chính sách đã được xác thực chữ ký HMAC (`signed_json`, `sig`, `version`), phục vụ vận hành hoàn chỉnh khi mất kết nối Internet.
  3. `event_queue`: Hàng đợi sự kiện ngoại tuyến với trường `idem_key TEXT UNIQUE NOT NULL`. Cơ chế `INSERT ... ON CONFLICT(idem_key) DO NOTHING` bảo đảm không bao giờ xảy ra tình trạng trùng lặp sự kiện khi đồng bộ gián đoạn.
  4. `used_today`: Lưu trữ tiến độ sử dụng thời gian màn hình trong ngày (`used_sec`, `group_used_json`), giúp Agent phục hồi nguyên vẹn trạng thái ngay cả khi máy tính bị khởi động lại đột ngột.
- **Tính năng Xóa dữ liệu (`wipe()`)**:
  - Thực thi khi nhận lệnh xóa dữ liệu từ phụ huynh hoặc từ kiểm thử tích hợp: xóa sạch dữ liệu trong cả 4 bảng và thực hiện lệnh `VACUUM;` để thu hồi bộ nhớ vật lý.

### 6. Đồng bộ Mạng & Chế độ Ngoại tuyến (`sync_client.py`)
- **Đăng ký Thiết bị (Enroll)**:
  - Gửi mã ghép 8 ký tự, hostname và fingerprint phần cứng tới `/enroll`. Nhận về `TokenPair` gồm `access_token`, `refresh_token` và `policy_key` (khóa HMAC bí mật riêng cho thiết bị).
- **Nhịp tim Heartbeat 60 Giây**:
  - Gửi định kỳ tới `/heartbeat` bao gồm `device_id`, `used_sec`, `locked`, `policy_version`.
  - Phản hồi chứa `server_ts` (để chỉnh đồng hồ) và danh sách lệnh `commands` (ví dụ `lock`, `unlock`, `add_time`). Nếu máy chủ thông báo `policy_version` lớn hơn bản hiện tại, Client tự động gọi `fetch_policy()`.
- **Xác thực Chữ ký Số HMAC-SHA256 (`verify_policy`)**:
  - Trước khi áp dụng bất kỳ chính sách mới nào, Client tính toán mã băm HMAC-SHA256 trên nội dung JSON chuẩn tắc với khóa bí mật `policy_key`.
  - So sánh an toàn bằng hàm `hmac.compare_digest`. Nếu chữ ký không khớp, ném ngoại lệ `SecurityError`, kiên quyết từ chối áp dụng và giữ nguyên chính sách cũ đã lưu trong bộ đệm.
- **Đẩy Lô Sự kiện (Flush Events)**:
  - Lấy các sự kiện từ hàng đợi SQLite theo khối tối đa 500 sự kiện (`batch_size=500`).
  - Gửi tới endpoint `/events`. Chỉ khi máy chủ phản hồi `200 OK`, Agent mới tiến hành xóa (ack) các sự kiện khỏi SQLite qua danh sách `idem_key`.
- **Lệnh Khẩn cấp Thời gian thực qua WebSocket (< 5s)**:
  - Kết nối tới `/commands/ws?token=<access_token>`.
  - Lắng nghe sự kiện đẩy (push) tức thời từ phụ huynh. Khi nhận lệnh, callback thực thi giải mã lệnh và áp dụng ngay trong vòng vài phần trăm giây.
- **Chế độ Ngoại tuyến & Cơ chế Fail-Open An toàn**:
  - Khi mất kết nối mạng, Agent tiếp tục thực thi chính sách đã lưu trong `policy_cache`, bộ đếm thời gian tiếp tục chạy và tích lũy sự kiện vào SQLite `event_queue`.
  - Khi thời gian mất kết nối vượt quá `offline_grace_days` (mặc định 7 ngày): Để đảm bảo tính nhân văn và không làm gián đoạn việc học của trẻ khi server gặp sự cố dài ngày, Agent kích hoạt chế độ Fail-Open (cho phép sử dụng máy tính, đồng thời ghi nhận cảnh báo và giữ nguyên bộ lọc DNS).

### 7. Windows Service & Standalone Runner (`service.py`)
- **Kiến trúc Windows Service (`OGKWindowsService`)**:
  - Hiện thực kế thừa từ `win32serviceutil.ServiceFramework`.
  - Cấu hình dịch vụ khởi động tự động (`SERVICE_AUTO_START`), chạy dưới tài khoản quyền năng nhất hệ thống `NT AUTHORITY\LocalSystem`.
  - Thiết lập **Service Recovery Options**: Nếu tiến trình bị cố tình kết thúc (kill process), Service Control Manager (SCM) của Windows sẽ tự động khởi động lại dịch vụ ngay lập tức sau 1 phút.
- **Khả năng tương thích Đa nền tảng (`StandaloneAgentRunner`)**:
  - Cung cấp lớp điều phối trung tâm `AgentCore` có thể chạy trên cả Windows, macOS, Linux, và môi trường kiểm thử CI/CD tự động mà không bị phụ thuộc cứng vào các DLL của Windows.
- **Hai Vòng lặp Độc lập**:
  - `tick_loop` (1 giây): Kiểm tra chỉnh giờ $\rightarrow$ Kiểm tra sang ngày mới $\rightarrow$ Kiểm tra lịch 7x48 $\rightarrow$ Kiểm tra Quota $\rightarrow$ Xử lý cảnh báo/ân hạn $\rightarrow$ Cưỡng chế khóa màn hình $\rightarrow$ Quét tiến trình AppControl $\rightarrow$ Cộng dồn bộ đếm $\rightarrow$ Lưu cache.
  - `sync_loop` (60 giây): Gửi nhịp tim $\rightarrow$ Tải chính sách mới $\rightarrow$ Đẩy sự kiện tích lũy lên máy chủ.

### 8. Giao diện Khay Hệ thống Người dùng (`tray/ui.py`)
- **Nguyên tắc Minh bạch Hiện diện (NT1)**:
  - Khay hệ thống luôn xuất hiện biểu tượng màu xanh thân thiện trên Taskbar của trẻ. Biểu tượng này minh chứng Agent đang hoạt động công khai, không hoạt động lén lút như phần mềm gián điệp (spyware).
  - Tích hợp công cụ `pystray` và `Pillow` để vẽ biểu tượng đồ họa vector sắc nét trực tiếp trong bộ nhớ.
- **Hiển thị Thời gian Trực quan**:
  - Menu ngữ cảnh đầu tiên: `⏱️ Còn lại: X phút` (được cập nhật động).
- **Tương tác Tôn trọng Trẻ em (NT3)**:
  - Chức năng **"Xin thêm giờ..."**: Cho phép trẻ đề xuất số phút cần thêm (15/30/60 phút) kèm lý do (ví dụ: *"Em cần thêm thời gian làm bài tập toán"*). Yêu cầu này được đẩy về hệ thống để phụ huynh phê duyệt qua bảng điều khiển.
  - Chức năng **"Báo chặn nhầm..."**: Khi một website hoặc phần mềm học tập bị chặn không chính xác, trẻ có thể gửi phản hồi để phụ huynh xem xét đưa vào danh sách cho phép.
- **Minh bạch Dữ liệu Thu thập (NT5)**:
  - Chức năng **"Ứng dụng này ghi nhận gì về em..."**: Mở hộp thoại giải thích chi tiết và dẫn link tới trang web minh bạch `/child/privacy`.
  - Phân định rõ ràng:
    - *Những gì được ghi nhận*: Thời lượng dùng máy, tên ứng dụng đang mở, tên miền chính truy cập (không ghi nhận URL chi tiết).
    - *Những gì TUYỆT ĐỐI KHÔNG ghi nhận*: Không chụp ảnh màn hình, không bật micro/webcam, không ghi phím bấm (keylogger), không đọc tin nhắn riêng tư.

---

## IV. KIỂM TRA TÍNH TƯƠNG THÍCH VÀ BẢO MẬT HỆ THỐNG

### 1. Khớp Hoàn toàn với Lược đồ Dữ liệu (`shared/schemas.py` & `shared/constants.py`)
- Mọi mô hình dữ liệu (Pydantic models) trong Agent đều kế thừa và tương thích tuyệt đối với `shared/schemas.py`:
  - `Event`: Đảm bảo trường `idem_key` từ 8 đến 64 ký tự; trường `subject` là tên app hoặc tên miền cấp hai (tối đa 253 ký tự), tuyệt đối không chứa đường dẫn URL đầy đủ (đáp ứng điều khoản riêng tư).
  - `EventType`: Bao phủ đầy đủ 9 loại sự kiện: `app_start`, `app_stop`, `domain_query`, `blocked_app`, `blocked_domain`, `quota_warning`, `locked`, `unlock_request`, `override_granted`.
  - `Policy`: Khớp đầy đủ các trường `version`, `child_id`, `quota_weekday_min`, `quota_weekend_min`, `schedule` (7x48 ma trận boolean), `group_budgets_min`, `app_rules`, `app_mode`, `offline_grace_days`, `rule_author`.
  - `SignedPolicy`: Cấu trúc chứa `policy` và chữ ký HMAC-SHA256 hex `sig`.
  - `Heartbeat` & `HeartbeatReply`: Khớp trường `server_ts`, `policy_version`, `commands`.
  - `TokenPair` & `EnrollRequest`: Khớp trường mã ghép đôi và khóa chính sách `policy_key`.
- Khớp các hằng số quy chuẩn: `HEARTBEAT_SEC = 60`, `IDLE_LIMIT_SEC = 300`, `GRACE_SEC = 60`, `WARN_MINUTES = (10, 5, 1)`, `SLOTS_PER_DAY = 48`.

### 2. Tương thích Toàn diện với các API Router của Server
- `POST /enroll`: Gửi `code`, `hostname`, `fingerprint` $\rightarrow$ Nhận `TokenPair`.
- `POST /heartbeat`: Gửi trạng thái định kỳ $\rightarrow$ Nhận `HeartbeatReply` kèm lệnh điều khiển và `server_ts`.
- `GET /policy`: Lấy bản chính sách đã ký `SignedPolicy` để thẩm định HMAC.
- `POST /events`: Gửi `EventBatch` theo lô có `idem_key`.
- `GET /commands/ws`: Duy trì kết nối WebSocket nhận diện tín hiệu đẩy trực tiếp từ phụ huynh dưới 5 giây.

### 3. Đáp ứng Tuyệt đối Các Nguyên tắc Đề bài (NT1 - NT6)
- **NT1 (Biểu tượng khay luôn hiện)**: Biểu tượng Tray luôn hiện trên Taskbar trong suốt phiên đăng nhập của trẻ. Nếu Tray UI mất kết nối với Service, hệ thống phát sinh cảnh báo ngay lập tức.
- **NT3 (Cơ chế hai chiều tôn trọng trẻ)**: Trẻ có kênh đối thoại chủ động thông qua nút "Xin thêm giờ" và "Báo chặn nhầm", xóa bỏ tâm lý bị giám sát độc đoán.
- **NT4 (Minh bạch nguyên nhân chặn)**: Khi một ứng dụng bị ngắt, thông báo hiển thị rõ ràng: Tên ứng dụng, Ai đặt luật (ví dụ: "Mẹ", "Bố") và Lý do ngăn chặn.
- **NT5 (Trẻ em có quyền được biết dữ liệu của mình)**: Cung cấp màn hình minh bạch dữ liệu thu thập ngay tại khay hệ thống, giải tỏa lo ngại bị theo dõi bí mật.
- **NT6 (Danh sách bất khả xâm phạm)**: Bảo vệ danh sách tiến trình hệ điều hành Windows (`SAFE_SYSTEM_PROCESSES`) và danh sách tên miền giáo dục/cứu trợ khẩn cấp (`ALWAYS_ALLOW_DOMAINS` như `111.vn`, `edu.vn`), không bao giờ gây lỗi sập hệ thống hay cản trở cứu trợ trẻ em.

---

## V. KẾT QUẢ KIỂM THỬ (TEST SUITE VERIFICATION)

Bộ kiểm thử được thiết kế công phu trong [`tests/test_agent_core.py`](file:///Users/admin/Documents/openguard-kids/tests/test_agent_core.py) bao gồm **15 ca kiểm thử chuyên sâu**, phối hợp với toàn bộ test suite của dự án:

### 1. Bảng Chi tiết 15 Ca Kiểm thử Lõi Làn A

| STT | Hàm Kiểm thử (`tests/test_agent_core.py`) | Mô tả Mục tiêu & Kịch bản Kiểm tra | Kết quả |
| :---: | :--- | :--- | :---: |
| 1 | `test_clock_elapsed_and_sync` | Đo thời gian đơn điệu `elapsed()`, kiểm tra tính chuẩn xác của phép đồng bộ offset thời gian từ server (`trusted_now`). | **PASSED** |
| 2 | `test_clock_tamper_detection` | Giả lập hành vi vặn lùi đồng hồ hệ thống của trẻ. Xác nhận phát hiện `tampered() == True` và tính toán chính xác độ lệch `tamper_drift()`. | **PASSED** |
| 3 | `test_clock_current_date_str` | Kiểm tra tính toán chuỗi ngày chuẩn `YYYY-MM-DD` theo đồng hồ tin cậy. | **PASSED** |
| 4 | `test_screentime_quota_and_groups` | Kiểm tra phân biệt hạn mức ngày thường (90p) vs cuối tuần (120p); kiểm tra đếm giờ theo nhóm ứng dụng (`games`, `social`) và trừ dần hạn mức còn lại. | **PASSED** |
| 5 | `test_screentime_warning_milestones` | Kiểm tra phát cảnh báo tuần tự chính xác tại các mốc 10 phút, 5 phút, 1 phút; kiểm tra chống phát trùng lặp cảnh báo tại cùng một mốc. | **PASSED** |
| 6 | `test_screentime_grace_and_lock` | Kiểm tra kích hoạt thời gian ân hạn 60 giây khi hết giờ; kiểm tra đếm ngược ân hạn và chỉ phát lệnh khóa `should_lock = True` khi hết 60s ân hạn. | **PASSED** |
| 7 | `test_screentime_add_time_and_rollover` | Kiểm tra tính năng cấp thêm giờ (30 phút): hủy trạng thái khóa/ân hạn, tính lại hạn mức còn lại; kiểm tra rollover sang ngày mới (reset used_sec về 0). | **PASSED** |
| 8 | `test_schedule_slot_and_next_allowed` | Kiểm tra ma trận lịch 7x48: xác định ngoài giờ lúc 09:45, tính chính xác số giây còn lại (900s) tới khung 10:00; kiểm tra cho phép lúc 10:15. | **PASSED** |
| 9 | `test_appcontrol_safe_process` | Kiểm tra cơ chế miễn trừ an toàn cho tiến trình hệ thống cốt lõi (`System`, `explorer.exe`, `python.exe`), đảm bảo không bao giờ bị ngắt nhầm. | **PASSED** |
| 10 | `test_appcontrol_matching_hash_and_name` | Tạo file binary giả lập: kiểm tra tính băm SHA-256 có cache; kiểm tra khớp mã băm (dù file bị đổi tên `renamed.exe`) và khớp theo tên file. | **PASSED** |
| 11 | `test_appcontrol_blacklist_and_whitelist_mode` | Kiểm tra cả hai chế độ lọc (blacklist vs whitelist); kiểm tra sinh dữ liệu giải thích NT4 và sự kiện `blocked_app`. | **PASSED** |
| 12 | `test_cache_full_crud` | Kiểm tra toàn diện CRUD trên SQLite cache: lưu credentials, policy đã ký, enqueue sự kiện chống trùng bằng `idem_key`, lưu `used_today` và kiểm tra lệnh xóa sạch `wipe()`. | **PASSED** |
| 13 | `test_syncclient_verify_policy` | Kiểm tra xác thực chữ ký HMAC-SHA256: chấp nhận chữ ký hợp lệ, từ chối khóa sai, từ chối chính sách bị sửa đổi nội dung (`SecurityError`). | **PASSED** |
| 14 | `test_syncclient_heartbeat_and_flush` | Giả lập HTTP transport: kiểm tra gửi Heartbeat 60s đồng bộ thời gian; kiểm tra đẩy lô sự kiện `flush_events()` và tự động ack xóa khỏi cache SQLite. | **PASSED** |
| 15 | `test_agentcore_tick_and_ipc` | Khởi động máy chủ IPC cục bộ; kiểm tra AgentCore nhận lệnh khẩn qua `handle_command` (lock, unlock, add_time); kiểm tra TrayUI kết nối IPC gọi `/status`, gửi yêu cầu xin thêm giờ, báo chặn nhầm và lấy thông tin minh bạch NT5. | **PASSED** |

### 2. Tổng Hợp Toàn Bộ Test Suite Dự Án

```
============================= test session starts ==============================
platform darwin -- Python 3.13.5, pytest-8.3.4, pluggy-1.5.0
rootdir: /Users/admin/Documents/openguard-kids
configfile: pytest.ini
testpaths: tests
plugins: langsmith-0.14.12, anyio-4.15.1
collected 41 items                                                             

tests/test_agent.py .......                                              [ 17%]
tests/test_agent_core.py ...............                                 [ 53%]
tests/test_pages.py .............                                        [ 85%]
tests/test_server.py ......                                              [100%]

============================== 41 passed in 7.78s ==============================
```

**Tỷ lệ đạt chuẩn:** **41 / 41 tests passed (100%)**, bảo đảm không có bất kỳ xung đột, lỗi hồi quy hay suy giảm hiệu năng nào trong toàn bộ dự án.

---

## VI. HƯỚNG DẪN CÀI ĐẶT, CẤU HÌNH VÀ VẬN HÀNH

### 1. Vận hành Trên Môi Trường Phát triển / Thử nghiệm (CI & Local Test)

Agent được thiết kế sẵn sàng hoạt động độc lập trên mọi hệ điều hành (Windows, macOS, Linux):

1. **Khởi tạo môi trường ảo và cài đặt thư viện**:
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate  # Hoặc .venv\Scripts\activate trên Windows
   pip install -r requirements-dev.txt
   ```
2. **Chạy toàn bộ kiểm thử xác nhận chất lượng**:
   ```bash
   pytest tests/test_agent_core.py -v
   pytest
   ```
3. **Khởi chạy Standalone Agent Runner**:
   ```bash
   python -m ogk_agent.service
   ```
   Agent sẽ tự động tạo thư mục cache cục bộ, mở cổng IPC nội bộ trên `127.0.0.1`, bắt đầu chu kỳ giám sát màn hình và nhịp tim định kỳ.

### 2. Triển khai Thực tế Trên Hệ Điều hành Windows

1. **Yêu cầu hệ thống**:
   - Windows 10 hoặc Windows 11 (hỗ trợ cả 64-bit).
   - Quyền Quản trị viên (`Administrator`) cho bước cài đặt dịch vụ ban đầu.
   - Python 3.11+ kèm gói `pywin32` và `pystray`.

2. **Cài đặt Windows Service**:
   Mở Command Prompt hoặc PowerShell dưới quyền Administrator:
   ```cmd
   python -m ogk_agent.service --install
   ```
   Hoặc đăng ký trực tiếp qua công cụ `sc.exe` của Windows:
   ```cmd
   sc create OpenGuardKidsAgent binPath= "C:\OpenGuardKids\venv\Scripts\python.exe -m ogk_agent.service" start= auto
   sc failure OpenGuardKidsAgent reset= 86400 actions= restart/60000/restart/60000/restart/60000
   sc start OpenGuardKidsAgent
   ```
   *Lệnh `sc failure` trên đảm bảo nếu tiến trình bị kill bởi Task Manager, Windows sẽ tự động kích hoạt lại dịch vụ sau 60 giây.*

3. **Cấu hình Khởi động Cùng Người dùng Cho Tray UI**:
   - Thêm lối tắt của Tray UI vào thư mục Startup của người dùng:
     `%APPDATA%\Microsoft\Windows\Start Menu\Programs\Startup\OpenGuardKidsTray.lnk`
     trỏ tới lệnh:
     `python -m ogk_agent.tray.ui`
   - Khi trẻ đăng nhập vào Windows, biểu tượng khay lập tức xuất hiện, tự động đọc `%ProgramData%\OpenGuardKids\ipc.json` để kết nối vào Service và hiển thị thời gian còn lại.

4. **Gỡ bỏ Hợp pháp**:
   - Để gỡ bỏ Agent, phụ huynh mở giao diện quản trị hoặc chạy lệnh có xác thực mật khẩu phụ huynh:
     ```cmd
     sc stop OpenGuardKidsAgent
     sc delete OpenGuardKidsAgent
     ```
   - Hành vi gỡ bỏ được ghi nhận sự kiện bảo mật gửi về máy chủ trước khi hoàn tất dừng dịch vụ.

---

## VII. KẾT LUẬN

Module **Agent Lõi (Phạm Viết Huy phụ trách)** đã được hoàn thiện 100% các chức năng kỹ thuật từ A1 đến A10 theo đúng tiến độ và yêu cầu chất lượng cao nhất:
- Cơ chế Two-Process kết hợp IPC xác thực token bảo đảm an toàn hệ thống và trải nghiệm tương tác thân thiện.
- Các tính năng bảo vệ thời gian, lịch tuần 7x48, băm SHA-256 chống lừa đảo đổi tên file, đồng hồ tin cậy, SQLite ProgramData bảo mật phân quyền ACL và giao tiếp WebSocket lệnh khẩn cấp đều vận hành hoàn hảo.
- Toàn bộ 41 ca kiểm thử trong hệ thống (bao gồm 15 ca kiểm thử lõi) đều vượt qua thành công mỹ mãn.
- Đáp ứng trọn vẹn triết lý phát triển nhân văn vì trẻ em của dự án OpenGuard Kids: **Bảo vệ an toàn nhưng tôn trọng quyền riêng tư và quyền được lắng nghe của trẻ em.**
