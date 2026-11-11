"""Kiểm soát ứng dụng (Duy).

TODO(Duy):
- psutil.process_iter -> (name, exe path) -> SHA-256 (cache theo mtime+size)
- khớp theo hash chứ không chỉ theo tên (notepad.exe đổi tên game.exe vẫn bị nhận diện)
- chặn: terminate tiến trình + gọi Tray hiển thị lý do + ai đặt luật (NT4)
- ghi event blocked_app / app_start / app_stop
"""
