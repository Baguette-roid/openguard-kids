"""DNS proxy 127.0.0.1:53 (Huy).

TODO(Huy):
- dnslib UDP+TCP server; tra dns_filter.decide(); chặn -> trả IP trang giải thích (block page) hoặc NXDOMAIN
- chuyển tiếp upstream, cache TTL, đo độ trễ p50/p95 (M4)
- SafeSearch: ánh xạ google/bing/duckduckgo -> forcesafesearch CNAME
- chặn endpoint DoH + miền canary use-application-dns.net
- ghi event domain_query/blocked_domain chỉ với tên miền cấp hai
"""
