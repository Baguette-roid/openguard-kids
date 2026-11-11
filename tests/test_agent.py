from datetime import datetime

from ogk_agent.clock import Clock
from ogk_agent.dns_filter import decide
from ogk_agent.schedule import allowed_now
from ogk_agent.screentime import ScreenTimeCounter


def test_dns_block_subdomain():
    assert decide("a.b.game.vn", ["game.vn"], []) == "block"


def test_dns_no_suffix_false_positive():
    assert decide("notgame.vn", ["game.vn"], []) == "allow"


def test_dns_always_allow_beats_block():
    assert decide("111.vn", ["111.vn"], []) == "allow"


def test_counter_skips_locked_and_idle():
    c = ScreenTimeCounter()
    c.tick(10, locked=True, idle_sec=0)
    c.tick(10, locked=False, idle_sec=300)
    c.tick(10, locked=False, idle_sec=0)
    assert c.used_sec == 10


def test_remaining():
    assert ScreenTimeCounter(120).remaining(3) == 60


def test_schedule_slots():
    sched = [[False] * 48 for _ in range(7)]
    sched[0][19] = True  # Thứ Hai 09:30-10:00
    assert allowed_now(sched, datetime(2026, 11, 9, 9, 45))
    assert not allowed_now(sched, datetime(2026, 11, 9, 10, 0))


def test_clock_not_tampered():
    assert not Clock().tampered()
