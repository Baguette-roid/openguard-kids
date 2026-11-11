"""Kiểm soát ứng dụng (AppControl):
- Quản lý quy tắc ứng dụng theo `policy.app_rules` và `policy.app_mode`
  (Action.allow = danh sách đen/chặn, Action.block = danh sách trắng/chỉ cho phép).
- Tính mã băm SHA-256 có bộ nhớ đệm (caching theo path, mtime, size) để tối ưu CPU.
- Khớp ưu tiên: SHA-256 (ưu tiên 1) > Tên file thực thi exe (ưu tiên 2).
- Miễn chặn vĩnh viễn các tiến trình hệ thống cốt lõi và tiến trình agent.
- Ngắt tiến trình vi phạm, trả về thông tin giải thích NT4 (ai đặt luật, lý do).
- Theo dõi vòng đời tiến trình để sinh sự kiện `app_start`, `app_stop` (với duration_sec)
  và `blocked_app`.
"""

from datetime import datetime
import hashlib
import logging
import os
from pathlib import Path
import sys
import time
import uuid

import psutil

from shared.schemas import Action, AppRule, Event, EventType, Policy

logger = logging.getLogger(__name__)

# Danh sách tiến trình hệ sinh thái Windows an toàn không bao giờ bị chặn
SAFE_SYSTEM_PROCESSES: set[str] = {
    "system",
    "system idle process",
    "registry",
    "smss.exe",
    "csrss.exe",
    "wininit.exe",
    "services.exe",
    "lsass.exe",
    "svchost.exe",
    "explorer.exe",
    "fontdrvhost.exe",
    "dwm.exe",
    "winlogon.exe",
    "spoolsv.exe",
    "taskhostw.exe",
    "sihost.exe",
    "ctfmon.exe",
    "dllhost.exe",
    "conhost.exe",
    "runtimebroker.exe",
    "searchindexer.exe",
    "startmenuexperiencehost.exe",
    "textinputhost.exe",
    "shellexperiencehost.exe",
    "searchapp.exe",
    "python.exe",
    "pythonw.exe",
    "python",
    "python3",
    "pytest",
    "pytest.exe",
}


class AppController:
    """Bộ điều khiển giám sát và chặn ứng dụng vi phạm chính sách."""

    def __init__(self, device_id: str = "") -> None:
        self.device_id: str = device_id
        # Cache SHA-256: (file_path, mtime, size) -> sha256_hex
        self._hash_cache: dict[tuple[str, float, int], str] = {}
        # Theo dõi tiến trình đang chạy: pid -> {name, exe, start_ts, groups}
        self._tracked_processes: dict[int, dict] = {}
        # Hàng đợi sự kiện do appcontrol sinh ra
        self._generated_events: list[Event] = []

    def get_file_sha256(self, file_path: str) -> str | None:
        """Tính SHA-256 của file thực thi với bộ nhớ đệm theo (path, mtime, size)."""
        try:
            p = Path(file_path)
            if not p.is_file():
                return None
            stat = p.stat()
            cache_key = (file_path, stat.st_mtime, stat.st_size)
            if cache_key in self._hash_cache:
                return self._hash_cache[cache_key]

            h = hashlib.sha256()
            with open(p, "rb") as f:
                while chunk := f.read(65536):
                    h.update(chunk)
            digest = h.hexdigest().lower()
            self._hash_cache[cache_key] = digest
            return digest
        except (PermissionError, FileNotFoundError, OSError):
            return None

    def is_safe_process(self, name: str, pid: int) -> bool:
        """Kiểm tra xem tiến trình có thuộc diện miễn trừ an toàn hay không."""
        # Miễn trừ chính agent này hoặc tiến trình python hiện tại
        if pid == os.getpid():
            return True

        clean_name = name.lower().strip()
        if clean_name in SAFE_SYSTEM_PROCESSES:
            return True

        # Miễn trừ nếu là tiến trình chạy script của openguard
        if "openguard" in clean_name or "ogk" in clean_name:
            return True

        return False

    def match_rule(
        self,
        name: str,
        exe_path: str | None,
        rules: list[AppRule],
    ) -> AppRule | None:
        """Khớp tiến trình với danh sách luật:

        1. Ưu tiên 1: Khớp theo mã băm SHA-256 (nếu luật có quy định sha256).
        2. Ưu tiên 2: Khớp theo tên file exe (không phân biệt hoa thường).
        """
        proc_hash: str | None = None
        if exe_path:
            proc_hash = self.get_file_sha256(exe_path)

        # 1. Khớp theo Hash (độ ưu tiên cao nhất)
        if proc_hash:
            for rule in rules:
                if rule.sha256 and rule.sha256.lower() == proc_hash:
                    return rule

        # 2. Khớp theo tên file exe
        clean_name = name.lower().strip()
        exe_basename = Path(exe_path).name.lower() if exe_path else ""

        for rule in rules:
            target_name = rule.name.lower().strip()
            if clean_name == target_name or (exe_basename and exe_basename == target_name):
                return rule

        return None

    def scan_processes(
        self,
        policy: Policy,
        terminate: bool = True,
        now_ts: float | None = None,
    ) -> list[dict]:
        """Quét toàn bộ tiến trình hệ thống:

        - Phát hiện tiến trình vi phạm dựa trên policy.app_rules và policy.app_mode.
        - Chặn / ngắt tiến trình vi phạm và tạo thông tin giải thích NT4.
        - Sinh sự kiện EventType.blocked_app, EventType.app_start, EventType.app_stop.
        - Trả về danh sách thông tin các tiến trình vi phạm vừa bị xử lý.
        """
        current_ts = int(now_ts if now_ts is not None else time.time())
        blocked_explanations: list[dict] = []
        current_pids: set[int] = set()

        for proc in psutil.process_iter(["pid", "name"]):
            try:
                pid = proc.info["pid"]
                name = proc.info.get("name") or ""

                if pid == 0:
                    continue

                current_pids.add(pid)

                # Kiểm tra miễn trừ an toàn trước để tránh truy vấn exe tốn CPU
                if self.is_safe_process(name, pid):
                    continue

                exe = ""
                try:
                    exe = proc.exe() or ""
                except (psutil.NoSuchProcess, psutil.AccessDenied):
                    pass

                matched_rule = self.match_rule(name, exe, policy.app_rules)

                # Xác định xem tiến trình có bị chặn hay không:
                # app_mode == Action.allow: mặc định cho phép -> app_rules là danh sách chặn (blacklist)
                # app_mode == Action.block: mặc định chặn -> app_rules là danh sách cho phép (whitelist)
                is_blocked = False
                matched_group: str | None = matched_rule.group if matched_rule else None

                if policy.app_mode == Action.allow:
                    # Chế độ blacklist: nếu khớp một luật trong danh sách -> chặn
                    if matched_rule is not None:
                        is_blocked = True
                else:
                    # Chế độ whitelist: nếu KHÔNG khớp luật nào trong danh sách -> chặn
                    if matched_rule is None:
                        is_blocked = True

                if is_blocked:
                    # Tiến trình vi phạm: thực hiện xử lý
                    explanation = {
                        "pid": pid,
                        "name": name,
                        "exe": exe,
                        "rule_author": policy.rule_author or "Phụ huynh",
                        "policy_version": policy.version,
                        "reason": f"Ứng dụng {name} bị chặn theo chính sách của {policy.rule_author or 'Phụ huynh'}.",
                        "action": "blocked",
                    }
                    blocked_explanations.append(explanation)

                    if terminate:
                        try:
                            proc.terminate()
                        except (psutil.NoSuchProcess, psutil.AccessDenied):
                            pass
                        except Exception as e:
                            logger.warning(f"Lỗi khi ngắt tiến trình PID {pid}: {e}")

                    # Sinh sự kiện blocked_app
                    idem = f"blk_{pid}_{current_ts}_{uuid.uuid4().hex[:8]}"
                    self._generated_events.append(
                        Event(
                            idem_key=idem,
                            ts=current_ts,
                            device_id=self.device_id,
                            child_id=policy.child_id,
                            type=EventType.blocked_app,
                            subject=name or Path(exe).name or "unknown.exe",
                            duration_sec=0,
                            policy_id=policy.version,
                        )
                    )
                else:
                    # Tiến trình hợp lệ: theo dõi app_start nếu mới xuất hiện
                    if pid not in self._tracked_processes:
                        self._tracked_processes[pid] = {
                            "name": name,
                            "exe": exe,
                            "start_ts": current_ts,
                            "group": matched_group,
                        }
                        # Sinh sự kiện app_start
                        idem = f"start_{pid}_{current_ts}_{uuid.uuid4().hex[:8]}"
                        self._generated_events.append(
                            Event(
                                idem_key=idem,
                                ts=current_ts,
                                device_id=self.device_id,
                                child_id=policy.child_id,
                                type=EventType.app_start,
                                subject=name or Path(exe).name or "unknown.exe",
                                duration_sec=0,
                                policy_id=policy.version,
                            )
                        )

            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
            except Exception as e:
                logger.debug(f"Bỏ qua lỗi quét tiến trình: {e}")

        # Kiểm tra các tiến trình đã dừng (app_stop)
        dead_pids = [pid for pid in self._tracked_processes if pid not in current_pids]
        for pid in dead_pids:
            pinfo = self._tracked_processes.pop(pid)
            duration = max(0, current_ts - pinfo.get("start_ts", current_ts))
            idem = f"stop_{pid}_{current_ts}_{uuid.uuid4().hex[:8]}"
            self._generated_events.append(
                Event(
                    idem_key=idem,
                    ts=current_ts,
                    device_id=self.device_id,
                    child_id=policy.child_id,
                    type=EventType.app_stop,
                    subject=pinfo.get("name") or "unknown.exe",
                    duration_sec=duration,
                    policy_id=policy.version,
                )
            )

        return blocked_explanations

    def get_active_groups(self) -> list[str]:
        """Lấy danh sách các nhóm ứng dụng đang hoạt động đồng thời."""
        groups: set[str] = set()
        for pinfo in self._tracked_processes.values():
            grp = pinfo.get("group")
            if grp:
                groups.add(grp)
        return sorted(list(groups))

    def pop_generated_events(self) -> list[Event]:
        """Lấy ra và làm trống danh sách sự kiện do AppController vừa sinh ra."""
        evs = self._generated_events
        self._generated_events = []
        return evs


# Hàm bọc tiện ích scan_processes độc lập
_default_controller = AppController()


def scan_processes(policy: Policy, terminate: bool = True) -> list[dict]:
    """Hàm bọc gọi AppController quét tiến trình."""
    return _default_controller.scan_processes(policy, terminate=terminate)
