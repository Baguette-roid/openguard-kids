import csv
from pathlib import Path

from ogk_agent.dns_filter import (
    DOH_DOMAINS, classify, decide_for, load_categories, second_level,
)
from shared.schemas import Action, Category, Policy

DATA = Path(__file__).resolve().parents[1] / "data"


def _policy(**kw) -> Policy:
    return Policy(version=1, child_id="c1", schedule=[[True] * 48] * 7, **kw)


def _test_set():
    with open(DATA / "test_domains.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def test_bo_kiem_thu_chi_tieu_de():
    rows = _test_set()
    assert len(rows) == 60
    edu = [r for r in rows if r["group"] == "education"]
    to_block = [r for r in rows if r["expected"] == "block"]
    assert len(edu) == 20
    blocked = sum(decide_for(r["domain"], None)[0] == "block" for r in to_block)
    assert blocked / len(to_block) >= 0.95, blocked
    assert len(to_block) == 30  # MXH 8 + trò chơi 7 + DoH 5 + mô phỏng 10
    to_allow = [r for r in rows if r["expected"] == "allow"]  # 20 giáo dục + 10 giải trí phù hợp lứa tuổi
    false_pos = [r["domain"] for r in to_allow if decide_for(r["domain"], None)[0] == "block"]
    assert false_pos == []
    # mô phỏng chỉ dùng miền trung tính .example/.test
    assert all(r["domain"].endswith((".example", ".test")) for r in rows if r["group"] == "simulated")


def test_csv_hop_le():
    with open(DATA / "categories.csv", encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    domains = [r["domain"] for r in rows]
    assert len(rows) >= 200
    assert len(domains) == len(set(domains))
    assert all(r["category"] in Category.__members__ for r in rows)
    assert all(r["domain"].endswith((".example", ".test")) for r in rows if r["category"] == "inappropriate")
    assert set(load_categories().values()) == set(Category)


def test_classify_khop_hau_to():
    assert classify("m.vi.wikipedia.org") == Category.education
    assert classify("www.tiktok.com") == Category.social
    assert classify("notwikipedia.org") == Category.uncategorized
    assert classify("khong-co.example") == Category.uncategorized


def test_thu_tu_uu_tien():
    p = _policy(allowed_domains=["roblox.com", "hanoi.edu.vn"], blocked_domains=["hanoi.edu.vn", "khanacademy.org"],
                rule_author="Mẹ")
    assert decide_for("www.roblox.com", p)[0] == "allow"  # allowed > danh mục
    assert decide_for("x.hanoi.edu.vn", p)[0] == "allow"  # miễn chặn vĩnh viễn
    p2 = _policy(allowed_domains=["olm.vn"], blocked_domains=["olm.vn", "khanacademy.org", "edu.vn"], rule_author="Mẹ")
    assert decide_for("olm.vn", p2)[0] == "allow"  # allowed > blocked
    assert decide_for("school.edu.vn", p2)[0] == "allow"  # vĩnh viễn > blocked
    action, reason = decide_for("www.khanacademy.org", p2)  # blocked > danh mục
    assert action == "block" and "Mẹ" in reason


def test_ly_do_danh_muc_va_ghi_de():
    action, reason = decide_for("www.facebook.com", _policy(rule_author="Bố"))
    assert action == "block" and "Mạng xã hội" in reason and "Bố" in reason
    p = _policy(category_actions={Category.entertainment: Action.block, Category.education: Action.block})
    assert decide_for("www.youtube.com", p)[0] == "block"
    assert decide_for("olm.vn", p)[0] == "block"
    assert decide_for("www.youtube.com", None)[0] == "allow"


def test_doh_bi_chan():
    assert all(decide_for(d, None)[0] == "block" for d in DOH_DOMAINS)
    assert decide_for("dns.google", _policy(category_actions={c: Action.allow for c in Category}))[0] == "block"


def test_second_level():
    assert second_level("a.b.vnexpress.net") == "vnexpress.net"
    assert second_level("x.y.hanoi.edu.vn") == "hanoi.edu.vn"
    assert second_level("dantri.com.vn.") == "dantri.com.vn"
    assert second_level("www.bbc.co.uk") == "bbc.co.uk"
    assert second_level("WWW.ABC.COM.AU") == "abc.com.au"
    assert second_level("edu.vn") == "edu.vn"
    assert second_level("localhost") == "localhost"
