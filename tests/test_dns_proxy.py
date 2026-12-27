import http.client

import pytest
from dnslib import QTYPE, RCODE, RR, A, DNSRecord
from dnslib.server import BaseResolver, DNSLogger, DNSServer

from ogk_agent.dns_proxy import BlockPage, DnsProxy
from shared.schemas import Action, Category, EventType, Policy


class FakeUpstream(BaseResolver):
    """Upstream giả: mọi tên -> 192.0.2.x (dải tài liệu), đếm số lần hỏi."""
    def __init__(self):
        self.asked = []

    def resolve(self, request, handler):
        self.asked.append(str(request.q.qname))
        reply = request.reply()
        if request.q.qtype == QTYPE.A:
            last = 2 if "forcesafesearch" in str(request.q.qname) else 1
            reply.add_answer(RR(request.q.qname, QTYPE.A, rdata=A(f"192.0.2.{last}"), ttl=300))
        return reply


@pytest.fixture(scope="module")
def upstream():
    fake = FakeUpstream()
    srv = DNSServer(fake, address="127.0.0.1", port=0, logger=DNSLogger(logf=lambda _s: None))
    srv.start_thread()
    yield fake, srv.server.server_address
    srv.stop()
    srv.server.server_close()


def policy(**kw):
    return Policy(version=1, child_id="c1", schedule=[[True] * 48] * 7, rule_author="Mẹ",
                  blocked_domains=["trochoi.example"],
                  allowed_domains=["google.com", "youtube.com", "bing.com"],
                  category_actions={Category.entertainment: Action.allow}, **kw)


@pytest.fixture
def proxy(upstream):
    events = []
    p = DnsProxy(lambda: policy(), lambda t, s, d: events.append((t, s, d)), upstream=upstream[1])
    return p, events


def ask(p, name, qtype="A"):
    return p.resolve(DNSRecord.question(name, qtype))


def test_forward_and_cache(proxy, upstream):
    p, events = proxy
    before = len(upstream[0].asked)
    r = ask(p, "www.wikipedia.org")
    assert r.header.rcode == RCODE.NOERROR and str(r.rr[0].rdata) == "192.0.2.1"
    ask(p, "www.wikipedia.org")
    assert len(upstream[0].asked) == before + 1  # lần 2 lấy từ cache
    assert events == [(EventType.domain_query, "wikipedia.org", 0)]


def test_block_returns_block_ip_not_error(proxy):
    p, events = proxy
    r = ask(p, "www.trochoi.example")
    assert r.header.rcode == RCODE.NOERROR and str(r.rr[0].rdata) == "127.0.0.1"
    r6 = ask(p, "www.trochoi.example", "AAAA")
    assert r6.header.rcode == RCODE.NOERROR and r6.rr == []
    assert events == [(EventType.blocked_domain, "trochoi.example", 0)]  # khử lặp


def test_dedupe_per_second_level_and_type(proxy):
    p, events = proxy
    for name in ("vnexpress.net", "a.vnexpress.net", "b.vnexpress.net", "example.com"):
        ask(p, name)
    assert events == [(EventType.domain_query, "vnexpress.net", 0), (EventType.domain_query, "example.com", 0)]
    p._seen = {k: v - 61 for k, v in p._seen.items()}  # 61 giây sau
    ask(p, "vnexpress.net")
    assert len(events) == 3


def test_safesearch_cname(proxy):
    p, _ = proxy
    r = ask(p, "www.google.com")
    assert r.rr[0].rtype == QTYPE.CNAME and str(r.rr[0].rdata) == "forcesafesearch.google.com."
    assert str(r.rr[1].rdata) == "192.0.2.2"
    assert str(ask(p, "www.youtube.com").rr[0].rdata) == "restrict.youtube.com."
    assert str(ask(p, "www.bing.com").rr[0].rdata) == "strict.bing.com."


def test_safesearch_off(upstream):
    p = DnsProxy(lambda: policy(safesearch=False), lambda *a: None, upstream=upstream[1])
    assert ask(p, "www.google.com").rr[0].rtype == QTYPE.A


def test_doh_and_canary_nxdomain(proxy):
    p, events = proxy
    assert ask(p, "use-application-dns.net").header.rcode == RCODE.NXDOMAIN
    assert ask(p, "dns.google").header.rcode == RCODE.NXDOMAIN
    assert events == [(EventType.blocked_domain, "dns.google", 0)]


def test_upstream_down_is_servfail():
    p = DnsProxy(lambda: None, lambda *a: None, upstream=("127.0.0.1", 9), timeout=0.3)
    assert ask(p, "example.com").header.rcode == RCODE.SERVFAIL


def test_real_udp(upstream):
    p = DnsProxy(lambda: policy(), lambda *a: None, upstream=upstream[1], listen=("127.0.0.1", 0))
    p.start()
    try:
        raw = DNSRecord.question("example.com").send("127.0.0.1", p.port, timeout=2)
        assert str(DNSRecord.parse(raw).rr[0].rdata) == "192.0.2.1"
        raw = DNSRecord.question("trochoi.example").send("127.0.0.1", p.port, tcp=True, timeout=2)
        assert str(DNSRecord.parse(raw).rr[0].rdata) == "127.0.0.1"
        if len(p._servers) == 4:  # máy có IPv6
            for tcp in (False, True):
                raw = DNSRecord.question("example.com").send("::1", p.port, tcp=tcp, timeout=2, ipv6=True)
                assert str(DNSRecord.parse(raw).rr[0].rdata) == "192.0.2.1"
    finally:
        p.stop()


def test_block_page_redirect():
    bp = BlockPage("https://127.0.0.1:8443/", listen=("127.0.0.1", 0))
    bp.start()
    try:
        c = http.client.HTTPConnection("127.0.0.1", bp.port, timeout=2)
        c.request("GET", "/duong/dan?x=1", headers={"Host": "www.trochoi.example"})
        r = c.getresponse()
        assert r.status == 302
        assert r.getheader("Location") == "https://127.0.0.1:8443/blocked?subject=trochoi.example"
        c = http.client.HTTPConnection("127.0.0.1", bp.port, timeout=2)
        c.request("GET", "/", headers={"Host": "<script>"})
        assert c.getresponse().getheader("Location").endswith("subject=")
    finally:
        bp.stop()
