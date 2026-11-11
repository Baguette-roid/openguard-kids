from shared.constants import ALWAYS_ALLOW_DOMAINS


def _matches(qname: str, rule: str) -> bool:
    qname, rule = qname.lower().rstrip("."), rule.lower().rstrip(".")
    return qname == rule or qname.endswith("." + rule)


def decide(qname: str, blocked: list[str], allowed: list[str]) -> str:
    """Trả về 'allow' | 'block'. Ưu tiên: miễn chặn vĩnh viễn > cho phép > chặn."""
    if any(_matches(qname, d) for d in (*ALWAYS_ALLOW_DOMAINS, *allowed)):
        return "allow"
    if any(_matches(qname, d) for d in blocked):
        return "block"
    return "allow"
