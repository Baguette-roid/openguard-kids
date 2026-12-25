# Giao diện "đồng hồ bầu trời"

Ngày: 2026-12-25. Trạng thái: đã làm.

## Yêu cầu
- FR1: Thời gian còn lại hiện bằng mặt trời (5 đến 18 giờ) hoặc mặt trăng (buổi tối). Ban ngày mặt trời lặn là hết giờ; buổi tối trăng lên đỉnh trời là hết giờ (trăng lặn là trời sáng nên không dùng). Luôn kèm số phút bằng chữ.
- FR2: Màn hình của trẻ có hình minh họa và icon màu, không chỉ có chữ.
- FR3: Chuyển trang mượt; tắt khi hệ điều hành bật giảm chuyển động.
- FR4: Người lớn dễ đọc: một font Be Vietnam Pro, không dùng font hoạt hình, cỡ chữ vừa phải.
- FR5: Không tải tài nguyên bên thứ ba; không thu thêm dữ liệu.

## Vòng 2 (sau khi hỏi người dùng)
- FR6: Trang của trẻ: cảnh lớn ở trên, nội dung nằm trên nền đất liền chân đồi, cả trang đổi màu theo giờ. Phụ huynh luôn nền sáng.
- FR7: Cú mèo là nhân vật chính: vui (còn từ nửa giờ chơi trở lên), bình thường, buồn ngủ (còn 10 phút trở xuống), ngủ (hết giờ), giơ cánh (trang bị chặn).
- FR8: Mốc 10, 5, 1 phút hiện trên vòm trời; hết giờ thì gợi ý việc khác.
- FR9: Tổng quan của phụ huynh cho thấy trước tiên thời gian còn lại và yêu cầu của con, trả lời ngay tại chỗ.
- Phong cách: tranh phẳng, nút dày bấm lún gần với Duolingo; ưu tiên màn hình máy tính.

## Vòng 3 (sau khi dùng thử)
- FR10: Máy bị khóa hoặc ngoài lịch thì trang trẻ nói rõ và cú ngủ, không báo "Còn N phút".
- FR11: Giờ cho thêm được tính vào hạn mức hôm nay ở mọi trang, hiện trong vài giây khi máy của con có mạng.
- FR13: Cho thêm giờ thì máy mở đúng số phút đó kể cả ngoài lịch, rồi lịch khóa lại. Phụ huynh đang khóa máy thì vẫn khóa.
- FR12: Lưu luật lỗi thì hiện lý do ngay trên form và giữ nguyên nội dung vừa nhập.

## Kế hoạch
SVG và CSS thuần trong `_macros.html`, `style.css`; `app.js` cập nhật đồng hồ mỗi 30 giây; khay Windows đổi biểu tượng theo giờ. API và CSDL giữ nguyên.

## Việc
- [x] Macro bầu trời, cú mèo, hình minh họa, icon
- [x] Áp dụng cho trang trẻ, phụ huynh, đăng nhập, bị chặn
- [x] Biểu tượng khay và cửa sổ lý do
- [x] Test, ảnh chụp máy tính và điện thoại
- [ ] Quay lại video demo
