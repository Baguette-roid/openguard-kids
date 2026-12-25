# Quay video demo bằng 2 laptop (khoảng 6 phút 30, có webcam góc dưới phải)

- **Laptop A:** máy chủ + trang của bố mẹ.
- **Laptop B:** máy của bé Na. Nên dùng máy ít việc quan trọng, vì sẽ bị khóa thật và bị đổi DNS trong lúc quay.
- Mỗi máy cài OBS riêng, dùng webcam của chính máy đó. Quay từng đoạn ngắn rồi ghép.

Lời thoại viết sẵn để tập. Hãy đổi thành cách nói của mình, thầy cần nghe các bạn hiểu bài chứ không phải đọc.

---

## Phần 1. Chuẩn bị

### Laptop A (làm đúng ngày quay, để biểu đồ có số liệu hôm nay)

Hai laptop dùng chung một Wi-Fi. Wi-Fi trường thường chặn các máy thấy nhau; khi đó phát 4G từ điện thoại cho cả hai. Đổi mạng thì IP đổi: chạy lại `start.ps1` và cài lại agent theo địa chỉ mới.

Mở PowerShell bằng quyền **Administrator** trong thư mục dự án:

```
powershell -ExecutionPolicy Bypass -File .\server\start.ps1    # để nguyên cửa sổ này
```

Script in ra địa chỉ cho phụ huynh (dưới đây gọi là `<IP>`) và dòng "Cài trên máy trẻ" dùng cho Laptop B. Mở thêm một PowerShell Administrator khác rồi:

1. Chạy `certutil -addstore -f Root certs\ca.pem` để trình duyệt không cảnh báo.
2. Mở `https://<IP>:8443`, đăng nhập `phuhuynh@demo.local` / `DemoPassword123`.
3. **Thiết bị:** gỡ `NA-LAPTOP` (máy giả trong dữ liệu mẫu), rồi tích đồng ý và **tạo mã ghép đôi** cho Na. Mã hết hạn sau 10 phút.
4. **Luật của Na:** tô lịch được dùng cả tuần, cả ngày; hạn mức hai ô để `90`; thêm `trochoi.example` vào "Luôn chặn"; lưu.

### Laptop B

Chép sang bằng USB: `may-con.zip` và **chỉ một tệp** `certs\ca.pem`. Không chép `data.key` hay `server.key`.
Cài Python 3.11 trở lên từ python.org, chọn **Install for all users**. Giải nén, mở PowerShell **Administrator** trong thư mục `openguard-kids`:

```
Set-ExecutionPolicy -Scope Process Bypass
certutil -addstore -f Root <đường dẫn>\ca.pem
$py = (Get-Command python).Source
& $py -m pip install -r agent\requirements.txt
.\agent\install.ps1 -ServerUrl https://<IP>:8443 -Pin "<pin>" -Code <MÃ> -Python $py
```

Tạo ứng dụng để thử chặn: bản đổi tên của Character Map có sẵn trong Windows.

```
$d = "$env:PUBLIC\Desktop\ThuChan"; $mui = Get-ChildItem C:\Windows\System32\*\charmap.exe.mui | Select-Object -First 1
New-Item -ItemType Directory -Force "$d\$($mui.Directory.Name)" | Out-Null
Copy-Item C:\Windows\System32\charmap.exe "$d\game.exe"
Copy-Item $mui.FullName "$d\$($mui.Directory.Name)\game.exe.mui"
(Get-FileHash C:\Windows\System32\charmap.exe).Hash        # chép mã này sang Laptop A
```

Trên **Laptop A**, trang Luật → Kiểm soát ứng dụng: tên `charmap.exe`, mở "Nâng cao", dán mã băm, để trống nhóm, lưu.
Trên **Laptop B**, kéo biểu tượng OpenGuard Kids từ mũi tên `^` ra thanh tác vụ.

### OBS trên cả hai máy (obsproject.com, miễn phí)

1. Settings → Video: `1920x1080`, 30 FPS. Settings → Output: ghi `mkv`, quay xong dùng File → Remux Recordings để ra `mp4`.
2. Thêm `Display Capture`, rồi `Video Capture Device` (webcam) nằm trên nó. Webcam rộng khoảng 340 px, góc dưới phải, **ngay trên thanh tác vụ**.
3. Trình duyệt: bấm `Ctrl` và `-` tới khi webcam không che nút Lưu luật.
4. Tắt thông báo Windows, Zalo, email. Ghi thử 20 giây rồi nghe lại.

---

## Phần 2. Những thứ cần mở sẵn để quay

| Đoạn | Máy | Mở sẵn |
| --- | --- | --- |
| 1 | A | `https://<IP>:8443/login` (đã đăng xuất) |
| 2 | A | `/parent?child=1` |
| 3 | A | `/parent/rules?child=1` |
| 4 | B | Màn hình Windows trống, thấy biểu tượng khay |
| 5 | B | Trình duyệt vừa dùng ở đoạn 4, và một PowerShell |
| 6 | B | Thư mục `ThuChan` trên màn hình nền |
| 7 | B | Trang của con; thêm một điện thoại để quay màn hình khóa |
| 8 | A và B | A: `/parent?child=1`. Điện thoại đặt sao cho thấy **cả hai laptop** |
| 9 | A | `/parent/audit?child=1` và `/parent/devices?child=1` |
| 10 | A | VS Code với 4 tệp bên dưới, và một PowerShell |

Mã nguồn quay ở đoạn 10, mỗi tệp dừng khoảng 5 giây:

| Tệp | Dòng | Cho thấy điều gì |
| --- | --- | --- |
| `shared/schemas.py` | 48–58 | Sự kiện chỉ có 7 trường, từ chối URL đầy đủ. `idem_key` là mã chống gửi trùng, không phải dữ liệu của trẻ |
| `agent/ogk_agent/limits.py` | 59–113 | Đếm giờ, nhắc 10/5/1 phút, 60 giây ân hạn |
| `agent/ogk_agent/dns_filter.py` | 97–115 | Thứ tự quyết định: trường học và 111 luôn được mở |
| `server/app/security.py` | 52–61 | Ký và kiểm tra luật bằng HMAC |

---

## Phần 3. Kịch bản

### Đoạn 1. Mở đầu (0:00–0:30) · Laptop A · Duy nói, cả nhóm có mặt

**Quay:** trang đăng nhập có cú mèo.

> Xin chào thầy và các bạn. Nhóm em gồm An và Huy phụ trách lập trình, em là Duy, phụ trách kiểm thử, đo đạc và báo cáo. Đề tài của nhóm là OpenGuard Kids, phần mềm giúp bố mẹ quản lý thời gian dùng máy tính của con.
> Nhóm theo ba nguyên tắc: con luôn biết phần mềm đang chạy, chỉ thu thập dữ liệu cần thiết, và đã chặn thì phải nói lý do.
> Hôm nay nhóm dùng hai laptop: máy này của bố mẹ, máy kia của bé Na.

### Đoạn 2. Trang của bố mẹ (0:30–1:10) · Laptop A · Duy

**Quay:** đăng nhập → Tổng quan → cuộn xuống biểu đồ, danh sách ứng dụng và tên miền.

> Em đăng nhập bằng tài khoản của mẹ. Ngay đầu trang là số phút Na còn lại hôm nay, bên cạnh là những điều con đang xin, mẹ trả lời được luôn tại đây.
> Kéo xuống là biểu đồ bảy ngày. Cột nét đứt là hạn mức, cột đậm là thời gian đã dùng.
> Dưới nữa là ứng dụng và tên miền dùng nhiều nhất. Phần mềm chỉ ghi tên, không ghi con gõ gì hay xem nội dung gì.

### Đoạn 3. Đặt luật (1:10–1:55) · Laptop A · Duy

**Quay:** đổi hạn mức 90 → 100 → kéo chuột trên lịch tuần, khóa từ 21 giờ rồi tô mở lại → cuộn qua nhóm nội dung → Lưu luật.

> Mẹ đặt hạn mức riêng cho ngày thường và cuối tuần. Lịch tuần chia theo từng ô ba mươi phút, chỉ cần kéo chuột để tô.
> Các trang web được chia thành sáu nhóm. Với trẻ từ sáu đến mười một tuổi, mạng xã hội, trò chơi trực tuyến và nội dung không phù hợp bị chặn sẵn.
> Em bấm Lưu luật. Trong vòng sáu mươi giây, luật mới sẽ tới máy của con.

### Đoạn 4. Màn hình của con (1:55–2:35) · Laptop B · Duy

**Quay:** chỉ vào biểu tượng khay → bấm chuột phải → "Ứng dụng này ghi nhận gì về em" → sang "Hôm nay" → bấm vào cú mèo.
**Lưu ý:** menu khay bật lên đúng chỗ webcam; quay cảnh này thì kéo webcam sang trái một chút.

> Đây là máy của bé Na. Biểu tượng này luôn hiện ở góc màn hình, phần mềm không có chế độ ẩn.
> Em bấm vào, trang dành cho con mở ra. Ban ngày có mặt trời, buổi tối có mặt trăng, cho con biết còn bao nhiêu giờ chơi mà không cần đọc nhiều.
> Con cũng xem được máy ghi những gì và không bao giờ ghi những gì.

### Đoạn 5. Chặn trang web (2:35–3:15) · Laptop B · Duy

**Quay:** gõ `http://trochoi.example` (phải có `http://`) → trang bị chặn → bấm "Em nghĩ bị chặn nhầm" → PowerShell gõ `nslookup www.google.com 127.0.0.1`.

> Em thử mở một trang mà mẹ đã chặn. Phần mềm không giả vờ mất mạng, mà nói rõ vì sao bị chặn và ai đặt luật. Nếu thấy chặn nhầm, con bấm nút này để báo mẹ.
> Việc lọc chạy ngay trên máy của con, bằng một máy chủ DNS cục bộ. Khi hỏi địa chỉ Google, kết quả được chuyển sang bản tìm kiếm an toàn.
> Có một giới hạn: với trang https, trình duyệt chỉ báo lỗi kết nối, vì nhóm không cài chứng chỉ giả lên máy của con.

### Đoạn 6. Chặn ứng dụng (3:15–3:45) · Laptop B · Duy

**Quay:** mở thư mục `ThuChan` → chạy `game.exe` → ứng dụng bị đóng, cửa sổ lý do hiện ra.

> Mẹ đã chặn ứng dụng Character Map. Em đổi tên nó thành game chấm exe để thử lách luật.
> Ứng dụng vẫn bị đóng, vì phần mềm nhận ra nó bằng mã băm SHA hai trăm năm sáu, không chỉ dựa vào tên. Con cũng thấy cửa sổ giải thích lý do.

### Đoạn 7. Hết giờ (3:45–4:40) · Laptop B · Duy

**Chuẩn bị:** xem Na đã dùng bao nhiêu phút, đặt hạn mức cả hai ô bằng số đó cộng 11, rồi đợi luật tới máy B.
**Quay:** thông báo còn 10 phút, 5 phút, 1 phút → cú mèo ngủ → cửa sổ lý do → Windows khóa. Tua nhanh lúc chờ và ghi chữ "đã tua nhanh".
**Lưu ý:** thỉnh thoảng di chuột, vì không thao tác quá 5 phút thì đồng hồ ngừng đếm. OBS thường không ghi được màn hình khóa, nên dùng điện thoại quay song song.

> Bây giờ là lúc sắp hết giờ. Con được nhắc trước mười phút, năm phút và một phút. Đoạn này nhóm đã tua nhanh.
> Hết giờ, con còn sáu mươi giây để lưu bài. Cú mèo đi ngủ và gợi ý việc khác như đọc truyện hay soạn cặp.
> Sau đó cửa sổ giải thích hiện ra, rồi máy mới khóa.

### Đoạn 8. Xin thêm giờ (4:40–5:20) · Cả hai laptop · Duy nói và dùng máy B, An dùng máy A

**Chuẩn bị:** ở A bấm "Thêm 15 phút" để mở được máy B sau đoạn 7.
**Nên thêm:** mở trang của mẹ trên điện thoại (cùng Wi-Fi với hai laptop) và bấm đồng ý từ đó, để thầy thấy trang dùng được trên điện thoại.
**Quay (điện thoại thấy cả hai màn hình):** ở B vào trang của con → "Xin thêm giờ" → "Làm bài tập". Ở A yêu cầu hiện ra → "Cho thêm 15 phút". Số phút ở B tăng lên. Sau đó ở A bấm "Khóa máy ngay", B khóa.

> Con đang làm dở bài nên bấm xin thêm giờ, chọn lý do có sẵn.
> Bên máy mẹ, yêu cầu hiện lên. Mẹ đồng ý, và chỉ vài giây sau máy của con được cộng mười lăm phút. Nếu đang ngoài lịch, máy cũng chỉ mở đúng mười lăm phút rồi khóa lại.
> Khi cần, mẹ khóa máy ngay từ xa được. Lệnh này tới trong vòng năm giây.

### Đoạn 9. Minh bạch và quyền riêng tư (5:20–5:45) · Laptop A · Duy

**Quay:** Nhật ký → Thiết bị → cuộn tới khung đỏ "Xóa toàn bộ dữ liệu". **Không bấm.**

> Mọi thay đổi đều vào nhật ký: ai đổi, lúc nào, giá trị cũ và mới. Con cũng xem được nhật ký này.
> Dữ liệu tự xóa sau chín mươi ngày. Mẹ cũng có thể xóa toàn bộ bất cứ lúc nào.

### Đoạn 10. Mã nguồn và kiểm thử (5:45–6:15) · Laptop A · An và Huy

**Quay:** An mở `schemas.py`, `security.py`; Huy mở `limits.py`, `dns_filter.py` → PowerShell chạy `.venv\Scripts\python -m pytest` (bấm chạy trước, cắt đoạn chờ).

> (An) Em phụ trách máy chủ và giao diện. Mỗi sự kiện chỉ có bảy trường dữ liệu và từ chối đường dẫn đầy đủ. Luật được ký để máy của con phát hiện nếu bị sửa.
> (Huy) Em phụ trách phần mềm trên máy của con. Đây là phần đếm giờ, và đây là phần quyết định chặn trang web. Nhóm có một trăm năm mươi tư bài kiểm thử tự động và tất cả đều qua. Với sáu mươi tên miền thử nghiệm, bộ lọc quyết định đúng cả sáu mươi.

Đọc đúng con số đang hiện trên màn hình nếu nó khác.

### Đoạn 11. Kết (6:15–6:30) · Laptop A · Duy nói, cả nhóm có mặt

> OpenGuard Kids không theo dõi lén, mà giúp bố mẹ và con cùng thống nhất cách dùng máy. Nhóm em cảm ơn thầy và các bạn đã theo dõi.

---

## Phần 4. Ghép và nộp

1. Đặt tên tệp theo đoạn: `01.mp4`, `02.mp4`... Ghép bằng Clipchamp (có sẵn trong Windows 11) hoặc CapCut.
2. Đoạn quay bằng điện thoại (7, 8): chèn khung mặt người nói vào góc dưới phải cho đồng nhất.
3. Kiểm tra: dài 5–7 phút, nghe rõ, webcam không che nút, không lộ mật khẩu thật hay thông báo riêng.
4. Thay `demo/video.mp4` cũ (bản AI dựng). Bỏ `video.srt` và `script.md` cũ vì không còn khớp.
5. Sửa dòng "Video demo" trong `docs/AI_USAGE.md`: AI soạn nháp kịch bản, sinh viên tự quay và nói.

**Quay xong, trả Laptop B về như cũ** (PowerShell Administrator, Laptop A vẫn đang chạy máy chủ):

```
.\agent\uninstall.ps1 -Python (Get-Command python).Source
certutil -delstore Root "OGK Lab CA"        # chạy cả trên Laptop A
```

## Khi gặp lỗi

| Hiện tượng | Cách xử lý |
| --- | --- |
| B không mở được `https://<IP>:8443` | Hai máy khác mạng, Wi-Fi chặn, hoặc A chưa chạy `start.ps1` bằng quyền Administrator |
| "Ghép đôi thất bại" | Mã quá 10 phút: tạo mã mới. Kiểm tra lại pin |
| Không thấy biểu tượng khay | Mở `services.msc`, xem "OpenGuard Kids Agent" có đang chạy không |
| Trang chặn không hiện | Gõ đủ `http://`; tắt "Use secure DNS" trong cài đặt trình duyệt |
| B khóa liên tục | Ở A bấm "Thêm 15 phút" hoặc "Mở khóa" |
| B mất mạng sau khi quay | Chạy `uninstall.ps1`, hoặc đặt DNS của card mạng về tự động |
