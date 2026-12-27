"""Kiểm soát ứng dụng: khớp theo tên tiến trình + SHA-256 tệp thực thi, kết thúc app bị chặn,
theo dõi cửa sổ trước để phát app_start/app_stop (chỉ app ở cửa sổ trước, xem API_CONTRACT)."""

import hashlib
import os
import time
from collections.abc import Callable, Iterable

import psutil

from shared.schemas import Action, AppRule, EventType, Policy

Emit = Callable[[EventType, str, int], None]

# Tiến trình vỏ Windows không bao giờ bị kết thúc ở chế độ danh sách cho phép.
# Chưa đủ: hộp thoại UAC, IME bên thứ ba cũng có thể hiện cửa sổ trước.
SHELL_ALLOW = frozenset({
    "explorer.exe", "searchhost.exe", "searchapp.exe", "startmenuexperiencehost.exe", "shellexperiencehost.exe",
    "lockapp.exe", "logonui.exe", "applicationframehost.exe", "textinputhost.exe", "taskmgr.exe",
    "systemsettings.exe", "consent.exe", "dwm.exe", "winlogon.exe", "csrss.exe",
    "smss.exe", "wininit.exe", "services.exe", "lsass.exe", "svchost.exe", "sihost.exe", "ctfmon.exe",
})

_hash_cache: dict[tuple[str, int, int], str] = {}
_MAX_HASH_FILE_BYTES = 200 * 1024 * 1024  # 200 MB


def file_sha256(path: str) -> str:
    st = os.stat(path)
    if st.st_size > _MAX_HASH_FILE_BYTES:
        raise OSError("Tệp thực thi quá lớn để băm đồng bộ")
    key = (path, st.st_mtime_ns, st.st_size)
    if key not in _hash_cache:
        if len(_hash_cache) >= 2048:
            _hash_cache.pop(next(iter(_hash_cache)))
        h = hashlib.sha256()
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        _hash_cache[key] = h.hexdigest()
    return _hash_cache[key]


def _safe_hash(exe: str | None) -> str | None:
    try:
        return file_sha256(exe) if exe else None
    except OSError:
        return None


def match_rule(name: str, exe: str | None, rules: list[AppRule]) -> AppRule | None:
    """Khớp theo tên (không phân biệt hoa thường) hoặc theo SHA-256: đổi tên tệp vẫn bị nhận ra."""
    low = (name or "").lower()
    for r in rules:
        if r.name.lower() == low:
            return r
    if any(r.sha256 for r in rules):
        digest = _safe_hash(exe)
        for r in rules:
            if digest and r.sha256 and r.sha256.lower() == digest:
                return r
    return None


def _foreground() -> tuple[int, str, str | None] | None:
    if os.name != "nt":
        import sys
        if sys.platform != "darwin":
            return None
        from ogk_agent.tray.ui import fg_pid
        pid = fg_pid()
        if not pid:
            return None
    else:
        import win32gui
        import win32process

        hwnd = win32gui.GetForegroundWindow()
        if not hwnd:
            return None
        pid = win32process.GetWindowThreadProcessId(hwnd)[1]
    try:
        p = psutil.Process(pid)
        return pid, p.name(), p.exe()
    except (psutil.Error, OSError):
        return None


def _procs() -> Iterable:
    return psutil.process_iter(["pid", "name", "exe"])


class AppControl:
    """`procs()` trả các đối tượng kiểu psutil.Process (có .info{pid,name,exe} và .terminate());
    `foreground()` trả (pid, tên, đường dẫn exe) của cửa sổ trước hoặc None. Cả hai thay được bằng fake khi test."""

    def __init__(self, emit: Emit, *, procs: Callable[[], Iterable] = _procs,
                 foreground: Callable[[], tuple[int, str, str | None] | None] = _foreground,
                 mono: Callable[[], float] = time.monotonic, own_pids: set[int] | None = None):
        self.emit, self.procs, self.foreground, self.mono = emit, procs, foreground, mono
        self.own_pids = own_pids if own_pids is not None else {os.getpid(), os.getppid()}
        self.current: tuple[str, str | None] | None = None  # (tên, exe) app đang ở cửa sổ trước
        self._since = 0.0

    def _verdict(self, name: str, exe: str | None, policy: Policy) -> str | None:
        """Trả lý do chặn (tiếng Việt, có người đặt luật) hoặc None nếu được chạy."""
        if name.lower() in SHELL_ALLOW:
            return None
        author = policy.rule_author or "phụ huynh"
        if policy.app_mode == Action.allow:
            # Luật có group là luật ngân sách nhóm, không phải luật chặn.
            rule = match_rule(name, exe, [r for r in policy.app_rules if not r.group])
            return f"Ứng dụng {name} bị chặn theo luật “{rule.name}” do {author} đặt." if rule else None
        if match_rule(name, exe, policy.app_rules):
            return None
        return f"Ứng dụng {name} không nằm trong danh sách ứng dụng được phép do {author} đặt."

    def scan(self, policy: Policy) -> list[tuple[str, str]]:
        """Kết thúc app bị chặn, phát blocked_app; trả [(tên tiến trình, lý do)] để tray hiện cửa sổ lý do (NT4).
        Chế độ danh sách cho phép chỉ xét app ở cửa sổ trước, không đụng tiến trình nền/hệ thống."""
        if policy.app_mode == Action.block:
            fg = self.foreground()
            if not fg:
                return []
            targets = [p for p in self.procs() if p.info.get("pid") == fg[0]]
        else:
            if not any(not r.group for r in policy.app_rules):
                return []
            targets = list(self.procs())
        killed = []
        for p in targets:
            info = p.info
            pid, name = info.get("pid"), info.get("name") or ""
            if not name or pid in self.own_pids or pid in (0, 4):
                continue
            reason = self._verdict(name, info.get("exe"), policy)
            if not reason:
                continue
            try:
                p.terminate()
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                continue
            killed.append((name, reason))
            self.emit(EventType.blocked_app, name, 0)
        return killed

    def track(self) -> None:
        """Gọi định kỳ: app cửa sổ trước đổi thì phát app_stop (kèm thời lượng) cho app cũ và app_start cho app mới."""
        fg = self.foreground()
        new = (fg[1], fg[2]) if fg else None
        if new and self.current and new[0].lower() == self.current[0].lower():
            return
        self.stop()
        if new:
            self.current, self._since = new, self.mono()
            self.emit(EventType.app_start, new[0], 0)

    def stop(self) -> None:
        """Kết thúc phiên cửa sổ trước hiện tại (khi khóa máy, tắt agent)."""
        if self.current:
            self.emit(EventType.app_stop, self.current[0], int(self.mono() - self._since))
            self.current = None

    def foreground_group(self, policy: Policy) -> str | None:
        """Nhóm ngân sách của app đang ở cửa sổ trước."""
        rule = self.current and match_rule(*self.current, policy.app_rules)
        return rule.group if rule else None
