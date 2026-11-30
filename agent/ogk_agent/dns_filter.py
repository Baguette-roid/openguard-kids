import csv
from functools import lru_cache
from pathlib import Path

from shared.constants import ALWAYS_ALLOW_DOMAINS
from shared.schemas import Action, Category, Policy

CATEGORIES_CSV = Path(__file__).resolve().parents[2] / "data" / "categories.csv"

# Chính sách mặc định cho trẻ 6–11 tuổi. Giải trí cho phép (phụ lục đề: "giải trí phù hợp lứa tuổi"
# là nhóm kiểm tra chặn nhầm; YouTube vẫn bị SafeSearch/Restricted). Bố mẹ chặn bằng category_actions.
DEFAULT_CATEGORY_ACTIONS: dict[Category, Action] = {
    Category.education: Action.allow,
    Category.uncategorized: Action.allow,
    Category.entertainment: Action.allow,
    Category.social: Action.block,
    Category.games: Action.block,
    Category.inappropriate: Action.block,
}

CATEGORY_LABELS = {
    Category.education: "Học tập",
    Category.entertainment: "Giải trí",
    Category.social: "Mạng xã hội",
    Category.games: "Trò chơi",
    Category.inappropriate: "Không phù hợp",
    Category.uncategorized: "Chưa phân loại",
}

# Điểm cuối DNS-over-HTTPS phổ biến: chặn riêng để trình duyệt không vượt qua bộ lọc (N5).
DOH_DOMAINS = (
    "dns.google",
    "dns.google.com",
    "cloudflare-dns.com",
    "mozilla.cloudflare-dns.com",
    "one.one.one.one",
    "dns.quad9.net",
    "doh.opendns.com",
    "dns.adguard.com",
    "dns.adguard-dns.com",
    "doh.cleanbrowsing.org",
    "dns.nextdns.io",
    "doh.dns.sb",
    "chrome.cloudflare-dns.com",
)

# Hậu tố 2 cấp phổ biến (không dùng thư viện Public Suffix List).
# shortcut: danh sách tay, thiếu hậu tố hiếm; cần chính xác hơn thì dùng PSL.
_TWO_LEVEL_SUFFIXES = {
    f"{sld}.{tld}"
    for tld in ("vn", "uk", "au", "jp", "kr", "cn", "tw", "sg", "nz", "br", "in", "th", "id", "my", "za")
    for sld in ("com", "edu", "gov", "net", "org", "co", "ac", "int", "info", "biz", "health", "name", "pro")
}


def _matches(qname: str, rule: str) -> bool:
    qname, rule = qname.lower().rstrip("."), rule.lower().rstrip(".")
    return qname == rule or qname.endswith("." + rule)


def second_level(qname: str) -> str:
    """`a.b.vnexpress.net` -> `vnexpress.net`; `x.y.edu.vn` -> `y.edu.vn`."""
    parts = qname.lower().rstrip(".").split(".")
    n = 3 if len(parts) >= 3 and ".".join(parts[-2:]) in _TWO_LEVEL_SUFFIXES else 2
    return ".".join(parts[-n:])


def decide(qname: str, blocked: list[str], allowed: list[str]) -> str:
    """Trả về 'allow' | 'block'. Ưu tiên: miễn chặn vĩnh viễn > cho phép > chặn."""
    if any(_matches(qname, d) for d in (*ALWAYS_ALLOW_DOMAINS, *allowed)):
        return "allow"
    if any(_matches(qname, d) for d in blocked):
        return "block"
    return "allow"


def load_categories(path: Path = CATEGORIES_CSV) -> dict[str, Category]:
    with open(path, encoding="utf-8", newline="") as f:
        return {row["domain"].strip().lower(): Category(row["category"].strip()) for row in csv.DictReader(f)}


@lru_cache(maxsize=1)
def _default_categories() -> dict[str, Category]:
    return load_categories()


def classify(qname: str, categories: dict[str, Category] | None = None) -> Category:
    """Khớp hậu tố như _matches: thử `a.b.c`, rồi `b.c`, rồi `c`."""
    cats = _default_categories() if categories is None else categories
    parts = qname.lower().rstrip(".").split(".")
    for i in range(len(parts)):
        hit = cats.get(".".join(parts[i:]))
        if hit:
            return hit
    return Category.uncategorized


def decide_for(qname: str, policy: Policy | None) -> tuple[str, str]:
    """('allow'|'block', lý do tiếng Việt cho trẻ). Thứ tự: miễn chặn vĩnh viễn > allowed > blocked > DoH > danh mục."""
    if any(_matches(qname, d) for d in ALWAYS_ALLOW_DOMAINS):
        return "allow", "Trang luôn được mở (trường học, khẩn cấp)."
    allowed = policy.allowed_domains if policy else []
    blocked = policy.blocked_domains if policy else []
    author = f" (người đặt: {policy.rule_author})" if policy and policy.rule_author else ""
    if any(_matches(qname, d) for d in allowed):
        return "allow", "Bố mẹ đã cho phép trang này."
    if any(_matches(qname, d) for d in blocked):
        return "block", f"Bố mẹ đã chặn trang này{author}."
    if any(_matches(qname, d) for d in DOH_DOMAINS):
        return "block", "Đây là dịch vụ đổi đường đi của mạng, có thể làm bộ lọc không hoạt động nên đã bị chặn."
    cat = classify(qname)
    actions = {**DEFAULT_CATEGORY_ACTIONS, **(policy.category_actions if policy else {})}
    label = CATEGORY_LABELS[cat]
    if actions[cat] == Action.block:
        return "block", f"Trang thuộc nhóm {label} — bố mẹ đã chặn nhóm này{author}."
    return "allow", f"Trang thuộc nhóm {label}, được phép mở."
