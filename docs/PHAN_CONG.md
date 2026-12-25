# Phân công — OpenGuard Kids (3 thành viên)

## Vai trò

| Người | Phụ trách chính | Thư mục |
| --- | --- | --- |
| **An** (trưởng nhóm) | Máy chủ và giao diện: FastAPI, đăng nhập, phân quyền, ký luật, WebSocket, trang phụ huynh và trang của trẻ; PRIVACY, THREATMODEL | `server/`, `dashboard/` |
| **Huy** (Phạm Viết Huy) | Phần mềm trên máy trẻ: dịch vụ Windows, đếm giờ, chặn ứng dụng, bộ lọc DNS, đồng bộ, khay hệ thống | `agent/`, `data/` |
| **Duy** | Kiểm thử thực tế, đo đạc và báo cáo: thử vượt rào, đo hiệu năng, thử mất mạng, cài trên máy sạch; báo cáo kỹ thuật, báo cáo chính, video demo | `docs/`, `demo/`, `tools/` |

## Chia theo chức năng

| Mục | An | Huy | Duy |
| --- | --- | --- | --- |
| F1 Thời gian | Trang đặt hạn mức, lịch | Đếm giờ, lịch, nhắc 10/5/1 phút, chống lùi đồng hồ | Thử hết giờ, đổi đồng hồ trên máy thật |
| F2 Lọc | Trang danh sách, danh mục | Chặn ứng dụng, DNS proxy, SafeSearch, DoH | Thử chặn trên máy thật |
| F3 Báo cáo | API báo cáo, trang báo cáo, xóa dữ liệu 90 ngày | Sinh sự kiện đúng lược đồ | Đối chiếu báo cáo với việc dùng máy thật |
| F4 Điều khiển | Phiên bản luật, HMAC, nhật ký, lệnh khẩn | Nhận lệnh, kiểm tra luật, chạy khi mất mạng | Đo độ trễ lệnh (dưới 5 giây) |
| F5 Bảo mật | Argon2id, phiên, CSRF, TLS, AES-GCM, STRIDE | Ghim chứng chỉ, phân quyền thư mục | Thử các cách vượt rào |
| Báo cáo M1–M6 | Góp ý M6 | Giải thích kỹ thuật M1, M2 | Đo M3, M4, M5; hoàn thiện cả sáu mục |

## Việc còn lại trước khi nộp

| Việc | Người làm | Người hỗ trợ |
| --- | --- | --- |
| [ ] Cài theo README trên laptop sạch, bấm giờ (đề: dưới 15 phút) | Duy | Huy |
| [ ] M3: thử ít nhất 7 cách vượt rào, ghi kết quả thật | Duy | Huy |
| [ ] M4: đo hiệu năng bằng `tools/measure_m4.py` | Duy | Huy |
| [ ] M5: thử mất mạng, tắt máy chủ, tắt agent; ghi thời gian phục hồi | Duy | An |
| [ ] Thử trang phụ huynh trên điện thoại thật | Duy | An |
| [ ] Sửa lỗi Duy tìm được ở máy chủ, giao diện | An | |
| [ ] Sửa lỗi Duy tìm được ở agent, DNS | Huy | |
| [ ] Hoàn thiện `BaoCaoKyThuatMang.pdf` | Duy | Huy |
| [ ] `BaoCao.docx`: tổng hợp, mở đầu, kiểm thử, kết luận | Duy | |
| [ ] `BaoCao.docx`: chương máy chủ, giao diện, bảo mật, pháp lý | An | Duy |
| [ ] `BaoCao.docx`: chương agent, bộ lọc DNS | Huy | Duy |
| [ ] Quay và dựng video demo | Duy | An, Huy |
| [ ] Chụp kết quả chạy test, rà lại `AI_USAGE.md` | An | Cả nhóm |
| [ ] Đọc hiểu mã nguồn, hỏi thử nhau trước vấn đáp | Cả nhóm | |

Phần trăm đóng góp: nhóm tự chốt sau khi xong các việc trên, theo việc thực tế đã làm.

## Quy ước

- Nhánh `main` bảo vệ; mỗi người một nhánh `an/…`, `huy/…`, `duy/…`, merge qua PR, người còn lại review.
- Mọi sự kiện/chính sách đi qua `shared/schemas.py`; muốn đổi phải báo cả nhóm.
- Chỉ dùng tên miền kiểm thử công khai, an toàn (xem đề: phạt 10 điểm).
- Mỗi người tự ghi vào `AI_USAGE.md` phần mình dùng AI.
- Chạy test: `pip install -r requirements-dev.txt && pytest`.
