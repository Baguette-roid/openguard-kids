"""DNS proxy 127.0.0.1:53 và [::1]:53 (UDP + TCP) và trang giải thích khi chặn.

- Chuyển tiếp lên upstream, cache theo TTL; upstream lỗi -> SERVFAIL thật.
- Chặn: trả A = block_ip (AAAA rỗng) để trình duyệt mở BlockPage, KHÔNG giả lỗi mạng.
- SafeSearch: Google/Bing/YouTube/DuckDuckGo -> CNAME tới bản an toàn + bản ghi đã phân giải của đích.
- DoH: NXDOMAIN cho canary use-application-dns.net (Firefox tự tắt DoH) và DOH_DOMAINS.
- Sự kiện: domain_query / blocked_domain, subject = tên miền cấp hai, 1 sự kiện/miền/loại/60 giây.

Giới hạn đã biết (nêu rõ, không vá kiểu mã độc):
- Chỉ lọc và ghi được khi máy dùng 127.0.0.1/::1 làm DNS (install.ps1 đặt; `run` thì phải tự đặt). Trẻ có quyền admin đổi DNS card mạng,
  dùng VPN, hay trình duyệt bật DoH/DoT với điểm cuối không có trong DOH_DOMAINS thì vượt được.
  Biện pháp: tài khoản trẻ là Standard user (không đổi được DNS), chính sách trình duyệt do install.ps1 đặt
  (Chrome/Edge `DnsOverHttpsMode=off`, Firefox `DNSOverHTTPS.Enabled=0`).
  Chưa chuyển hướng cổng 53 bằng WFP/tường lửa: cần driver/quy tắc hệ thống, ngoài phạm vi đồ án.
- HTTPS: miền bị chặn trỏ về 127.0.0.1 nhưng BlockPage chỉ nghe HTTP cổng 80. Truy cập https://
  sẽ báo lỗi kết nối/chứng chỉ của trình duyệt (không có chứng chỉ hợp lệ cho miền đó — cố ý,
  không cài CA giả để nghe lén). Chỉ http:// mới được chuyển tới trang lý do; sự kiện
  blocked_domain vẫn được ghi để phụ huynh/trẻ xem lý do trên dashboard.
"""
import logging
import re
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import quote

from dnslib import AAAA, CNAME, QTYPE, RCODE, RR, A, DNSQuestion, DNSRecord
from dnslib.server import BaseResolver, DNSLogger, DNSServer

from ogk_agent.config import SERVER_URL
from ogk_agent.dns_filter import DOH_DOMAINS, decide_for, second_level
from shared.schemas import EventType, Policy

log = logging.getLogger(__name__)
CANARY = "use-application-dns.net"
DEDUPE_SEC = 60
BLOCK_TTL = 60
_YOUTUBE = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtubei.googleapis.com",
            "youtube.googleapis.com", "www.youtube-nocookie.com"}
_GOOGLE = re.compile(r"^(?:(?:www|encrypted|m|images)\.)?google\.[a-z]{2,3}(\.[a-z]{2})?$")


def _under(qname: str, domains) -> bool:
    return any(qname == d or qname.endswith("." + d) for d in domains)


def safesearch_target(qname: str) -> str | None:
    if _GOOGLE.match(qname):
        return "forcesafesearch.google.com"
    if qname in ("bing.com", "www.bing.com"):
        return "strict.bing.com"
    if qname in _YOUTUBE:
        return "restrict.youtube.com"
    if qname in ("duckduckgo.com", "www.duckduckgo.com"):
        return "safe.duckduckgo.com"
    return None


class DnsProxy(BaseResolver):
    def __init__(self, get_policy: Callable[[], Policy | None],
                 emit: Callable[[EventType, str, int], None],
                 upstream=("1.1.1.1", 53), listen=("127.0.0.1", 53), block_ip="127.0.0.1",
                 timeout: float = 2.0):
        self.get_policy, self.emit = get_policy, emit
        self.upstream, self.listen, self.block_ip, self.timeout = upstream, listen, block_ip, timeout
        self._cache: dict[tuple[str, int], tuple[float, DNSRecord]] = {}
        self._seen: dict[tuple[EventType, str], float] = {}
        self._lock = threading.Lock()
        self._servers: list[DNSServer] = []
        self.port = listen[1]

    # --- socket ---
    def start(self) -> None:
        quiet = DNSLogger(logf=lambda _s: None)  # không in tên miền ra log
        udp = DNSServer(self, address=self.listen[0], port=self.listen[1], logger=quiet)
        self.port = udp.server.server_address[1]  # listen cổng 0 -> lấy cổng thật, TCP dùng chung
        tcp = DNSServer(self, address=self.listen[0], port=self.port, tcp=True, logger=quiet)
        self._servers = [udp, tcp]
        if self.listen[0] == "127.0.0.1":  # card mạng có IPv6 hỏi DNS qua ::1
            try:
                for is_tcp in (False, True):
                    self._servers.append(DNSServer(self, address="::1", port=self.port, tcp=is_tcp, logger=quiet))
            except OSError as e:  # máy tắt IPv6: IPv4 vẫn đủ
                log.warning("Không mở được DNS proxy trên ::1: %s", e)
        for s in self._servers:
            s.start_thread()

    def stop(self) -> None:
        for s in self._servers:
            s.stop()
            s.server.server_close()
        self._servers = []

    # --- xử lý ---
    def resolve(self, request: DNSRecord, handler=None) -> DNSRecord:
        reply = request.reply()
        if not request.questions:
            reply.header.rcode = RCODE.FORMERR
            return reply
        qname = str(request.q.qname).rstrip(".").lower()
        qtype = request.q.qtype
        policy = self.get_policy()

        if qname == CANARY or _under(qname, DOH_DOMAINS):
            if qname != CANARY:  # canary do Firefox tự hỏi, không phải trẻ truy cập
                self._event(EventType.blocked_domain, qname)
            reply.header.rcode = RCODE.NXDOMAIN
            return reply

        if decide_for(qname, policy)[0] == "block":
            self._event(EventType.blocked_domain, qname)
            if qtype in (QTYPE.A, QTYPE.ANY):
                reply.add_answer(RR(request.q.qname, QTYPE.A, rdata=A(self.block_ip), ttl=BLOCK_TTL))
            return reply  # AAAA/khác: NOERROR rỗng để trình duyệt dùng IPv4 -> BlockPage

        self._event(EventType.domain_query, qname)
        target = safesearch_target(qname) if (policy is None or policy.safesearch) else None
        try:
            if target:
                reply.add_answer(RR(request.q.qname, QTYPE.CNAME, rdata=CNAME(target), ttl=300))
                for rr in self._lookup(target, qtype).rr:
                    reply.add_answer(rr)
                return reply
            ans = self._lookup(qname, qtype)
        except OSError:
            reply.header.rcode = RCODE.SERVFAIL  # lỗi upstream thật, không phải giả
            return reply
        reply.header.rcode = ans.header.rcode
        for rr in ans.rr:
            reply.add_answer(rr)
        for rr in ans.auth:
            reply.add_auth(rr)
        return reply

    def _lookup(self, qname: str, qtype: int) -> DNSRecord:
        key, now = (qname, qtype), time.monotonic()
        with self._lock:
            hit = self._cache.get(key)
            if hit and hit[0] > now:
                return hit[1]  # TTL không giảm dần trong cache, chấp nhận được với proxy cục bộ
        if qtype not in QTYPE.forward:
            ans = DNSRecord(q=DNSQuestion(qname, qtype)).reply()
            ans.header.rcode = RCODE.NOTIMP
            return ans
        ans = self._forward(DNSRecord(q=DNSQuestion(qname, qtype)))
        ttl = min((rr.ttl for rr in ans.rr), default=0)
        ttl = min(ttl, 3600)
        if ttl > 0 and ans.header.rcode == RCODE.NOERROR:
            with self._lock:
                if len(self._cache) > 10000:
                    self._cache.clear()
                self._cache[key] = (now + ttl, ans)
        return ans

    def _forward(self, q: DNSRecord) -> DNSRecord:
        # Hỏi upstream qua UDP và kiểm tra nguồn + transaction ID để chống cache poisoning.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(self.timeout)
            sock.sendto(q.pack(), self.upstream)
            while True:
                data, addr = sock.recvfrom(8192)
                if addr[0] != self.upstream[0] or addr[1] != self.upstream[1]:
                    continue
                ans = DNSRecord.parse(data)
                if ans.header.id == q.header.id and ans.header.qr == 1:
                    return ans

    def _event(self, etype: EventType, qname: str) -> None:
        sl, now = second_level(qname), time.monotonic()
        with self._lock:
            if len(self._seen) > 2000:
                self._seen = {k: t for k, t in self._seen.items() if now - t < DEDUPE_SEC}
            if now - self._seen.get((etype, sl), -DEDUPE_SEC) < DEDUPE_SEC:
                return
            self._seen[(etype, sl)] = now
        self.emit(etype, sl, 0)


_HOST = re.compile(r"^[a-z0-9.-]{1,253}$")


class BlockPage:
    """HTTP nhỏ trên 127.0.0.1:80: mọi yêu cầu -> 302 tới trang lý do chặn trên server.
    Chỉ HTTP; giới hạn HTTPS xem docstring của module."""

    def __init__(self, server_url: str = SERVER_URL, listen=("127.0.0.1", 80)):
        base = server_url.rstrip("/")

        class Handler(BaseHTTPRequestHandler):
            def setup(self):
                super().setup()
                self.request.settimeout(5.0)

            def do_GET(self):
                host = (self.headers.get("Host") or "").split(":")[0].lower().rstrip(".")
                subject = second_level(host) if _HOST.match(host) else ""  # Host do client gửi: lọc ký tự
                self.send_response(302)
                self.send_header("Location", f"{base}/blocked?subject={quote(subject)}")
                self.send_header("Content-Length", "0")
                self.end_headers()

            do_HEAD = do_POST = do_GET

            def log_message(self, *_a):  # không ghi tên miền/đường dẫn ra log
                pass

        self._httpd = ThreadingHTTPServer(listen, Handler)
        self._httpd.daemon_threads = True
        self.port = self._httpd.server_address[1]

    def start(self) -> None:
        threading.Thread(target=self._httpd.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
