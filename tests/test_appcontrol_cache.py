import psutil

from ogk_agent.appcontrol import AppControl, file_sha256
from ogk_agent.cache import Cache, secure_dir
from ogk_agent.events import make_event
from shared.schemas import Action, AppRule, EventType, Policy, SignedPolicy

SCHED = [[True] * 48 for _ in range(7)]


class FakeProc:
    def __init__(self, pid, name, exe=None, deny=False):
        self.info = {"pid": pid, "name": name, "exe": exe}
        self.deny, self.killed = deny, False

    def terminate(self):
        if self.deny:
            raise psutil.AccessDenied(self.info["pid"])
        self.killed = True


def policy(**kw):
    return Policy(version=1, child_id="c1", schedule=SCHED, rule_author="Bố", **kw)


def make(procs=(), fg=None, clock=None):
    out = []
    ac = AppControl(lambda t, s, d: out.append((t, s, d)), procs=lambda: list(procs),
                    foreground=lambda: fg[0] if fg else None,
                    mono=(lambda: clock[0]) if clock else (lambda: 0.0), own_pids={999})
    return ac, out


def test_renamed_exe_caught_by_hash(tmp_path):
    original = tmp_path / "notepad.exe"
    original.write_bytes(b"MZ fake binary")
    renamed = tmp_path / "game.exe"
    renamed.write_bytes(original.read_bytes())
    sha = file_sha256(str(original))
    procs = [FakeProc(10, "game.exe", str(renamed)), FakeProc(11, "calc.exe", None), FakeProc(999, "notepad.exe")]
    ac, out = make(procs)
    killed = ac.scan(policy(app_rules=[AppRule(name="notepad.exe", sha256=sha)]))
    assert [k[0] for k in killed] == ["game.exe"] and "Bố" in killed[0][1]
    assert procs[0].killed and not procs[1].killed and not procs[2].killed  # không tự kết thúc agent
    assert out == [(EventType.blocked_app, "game.exe", 0)]


def test_blocklist_by_name_and_access_denied():
    procs = [FakeProc(10, "Game.EXE"), FakeProc(11, "game.exe", deny=True), FakeProc(12, "edu.exe")]
    ac, _ = make(procs)
    rules = [AppRule(name="game.exe"), AppRule(name="edu.exe", group="hoc")]  # luật có group không phải luật chặn
    assert [k[0] for k in ac.scan(policy(app_rules=rules))] == ["Game.EXE"]


def test_allowlist_only_touches_foreground_and_spares_shell():
    procs = [FakeProc(10, "game.exe"), FakeProc(20, "explorer.exe"), FakeProc(30, "svchost.exe")]
    p = policy(app_mode=Action.block, app_rules=[AppRule(name="word.exe")])
    ac, _ = make(procs, fg=[(20, "explorer.exe", None)])
    assert ac.scan(p) == []
    ac, _ = make(procs, fg=[(10, "game.exe", None)])
    killed = ac.scan(p)
    assert [k[0] for k in killed] == ["game.exe"] and "được phép" in killed[0][1]
    assert not procs[2].killed


def test_foreground_tracking_emits_start_stop_with_duration():
    fg, clock = [(1, "word.exe", None)], [100.0]
    ac, out = make(fg=fg, clock=clock)
    ac.track()
    clock[0] = 130.0
    ac.track()  # vẫn app cũ: không phát gì
    fg[0] = (2, "game.exe", None)
    clock[0] = 160.0
    ac.track()
    assert ac.foreground_group(policy(app_rules=[AppRule(name="game.exe", group="games")])) == "games"
    fg[0] = None  # khóa máy/không có cửa sổ
    clock[0] = 170.0
    ac.track()
    assert out == [(EventType.app_start, "word.exe", 0), (EventType.app_stop, "word.exe", 60),
                   (EventType.app_start, "game.exe", 0), (EventType.app_stop, "game.exe", 10)]


def test_cache_roundtrip_queue_and_wipe(tmp_path):
    c = Cache(tmp_path / "sub" / "agent.db")
    assert c.load_policy() is None
    sp = SignedPolicy(policy=policy(), sig="ab")
    c.save_policy(sp)
    assert c.load_policy() == sp
    evs = [make_event(EventType.app_stop, "word.exe", device_id="d", child_id="c1", policy_id=1, duration_sec=5)
           for _ in range(3)]
    for e in evs + evs[:1]:
        c.enqueue(e)  # idem_key trùng bị bỏ qua
    assert c.pending() == evs
    c.ack([evs[0].idem_key])
    assert c.pending(limit=1) == [evs[1]]
    c.set("token", "t")
    c.set("used_sec", 42)
    assert c.get("used_sec") == "42" and c.get("x", "d") == "d"
    c.wipe()
    assert c.pending() == [] and c.get("used_sec") is None
    assert c.get("token") == "t" and c.load_policy() == sp
    assert c._run("PRAGMA journal_mode")[0][0] == "wal"
    c.close()
    secure_dir(tmp_path)  # không lỗi khi không phải admin
