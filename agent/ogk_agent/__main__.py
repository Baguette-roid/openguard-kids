"""python -m ogk_agent enroll <MÃ> | run | tray | uninstall-check <email>

run: chạy agent ở cửa sổ dòng lệnh (demo, không cần cài service; DNS proxy cần quyền admin).
uninstall-check: đọc mật khẩu phụ huynh từ stdin, xác thực qua server, ghi sự kiện gỡ cài đặt. Mã thoát 0 = đúng.
"""
import logging
import sys

from ogk_agent.config import DATA_DIR


def main(argv: list[str]) -> int:
    for f in (sys.stdout, sys.stdin):  # pythonw (tray) không có stdout/stdin
        if f:
            f.reconfigure(encoding="utf-8")  # mật khẩu có dấu từ uninstall.ps1
    cmd = argv[0] if argv else ""
    if cmd == "tray":
        from ogk_agent.tray.ui import main as tray_main
        return tray_main()
    if cmd not in ("enroll", "run", "uninstall-check"):
        print(__doc__)
        return 2
    from ogk_agent.service import build_agent
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    agent = build_agent()
    if cmd == "enroll" and len(argv) == 2:
        agent.sync.enroll(argv[1])
        print(f"Đã ghép đôi thiết bị {agent.sync.device_id}; chính sách version {agent.sync.policy.version}.")
        return 0
    if cmd == "run":
        print(f"Agent đang chạy (dữ liệu: {DATA_DIR}). Ctrl+C để dừng.")
        try:
            agent.run()
        except KeyboardInterrupt:
            agent.stop_event.set()
        return 0
    if cmd == "uninstall-check" and len(argv) == 2:
        if not agent.sync.parent_login_ok(argv[1], sys.stdin.readline().rstrip("\r\n")):
            print("Mật khẩu phụ huynh không đúng.")
            return 1
        from shared.schemas import EventType
        agent.emit(EventType.agent_status, "uninstall")
        try:
            agent.sync.push_events()
        except Exception as e:  # vẫn cho gỡ: phụ huynh đã xác thực
            print(f"Không gửi được sự kiện gỡ cài đặt: {e}")
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
