"""Đo hiệu năng cho mục M4 của báo cáo kỹ thuật mạng. Mỗi phép đo ≥ 30 mẫu, xuất CSV.

Ba lệnh con (chạy `python tools/measure_m4.py <lệnh> --help` để xem tham số):

  proc    CPU (%) và RAM (RSS, MB) của tiến trình agent, lấy theo --pid hoặc --name (psutil).
          Chạy hai lần: --label idle (máy rảnh) và --label peak (đang duyệt web, mở nhiều app).
  dns     Độ trễ phân giải DNS (ms) bằng dnslib, gửi thẳng tới từng --resolver.
          "Có agent" = 127.0.0.1 (DNS proxy của agent); "không agent" = upstream, vd 1.1.1.1.
  policy  Độ trễ áp chính sách (s): PUT /policy/{child_id} rồi poll trang /parent/devices
          cho tới khi thiết bị báo policy_version mới qua heartbeat.

Mọi lệnh ghi thêm (append) vào cùng một CSV: metric,label,sample,value,unit — rồi in p50/p95.
"""
import argparse
import csv
import json
import re
import statistics
import sys
import time
from pathlib import Path

SAFE_DOMAINS = ("example.com", "example.org", "wikipedia.org", "vnexpress.net", "tuoitre.vn",
                "moet.gov.vn", "khanacademy.org", "hocmai.vn", "olm.vn", "vietjack.com")
FIELDS = ("metric", "label", "sample", "value", "unit")


def percentile(values: list[float], p: float) -> float:
    """Phân vị theo phương pháp nearest-rank (không nội suy), p trong [0, 100]."""
    if not values:
        raise ValueError("không có mẫu")
    s = sorted(values)
    k = max(1, -(-len(s) * p // 100))  # ceil(n*p/100), tối thiểu 1
    return s[int(k) - 1]


def summarize(rows: list[dict]) -> dict[tuple[str, str], dict]:
    groups: dict[tuple[str, str], list[float]] = {}
    for r in rows:
        groups.setdefault((r["metric"], r["label"]), []).append(float(r["value"]))
    return {k: {"n": len(v), "p50": percentile(v, 50), "p95": percentile(v, 95),
                "mean": statistics.fmean(v), "max": max(v)} for k, v in groups.items()}


def write_csv(path: Path, rows: list[dict]) -> None:
    new = not path.exists() or path.stat().st_size == 0
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        if new:
            w.writeheader()
        w.writerows(rows)


def row(metric: str, label: str, i: int, value: float, unit: str) -> dict:
    return {"metric": metric, "label": label, "sample": i, "value": round(value, 3), "unit": unit}


# ---- CPU/RAM ----

def find_process(pid: int | None, name: str | None, psutil):
    if pid:
        return psutil.Process(pid)
    for p in psutil.process_iter(["name", "cmdline"]):
        text = " ".join([p.info["name"] or ""] + (p.info["cmdline"] or [])).lower()
        if name.lower() in text:
            return p
    raise SystemExit(f"Không tìm thấy tiến trình chứa '{name}'")


def sample_proc(proc, n: int, interval: float, label: str) -> list[dict]:
    proc.cpu_percent(None)  # lần gọi đầu luôn trả 0, chỉ để mồi
    rows = []
    for i in range(1, n + 1):
        cpu = proc.cpu_percent(interval)  # % một lõi, trung bình trong `interval` giây
        rows += [row("cpu", label, i, cpu, "%"), row("rss", label, i, proc.memory_info().rss / 2**20, "MB")]
    return rows


# ---- DNS ----

def sample_dns(resolver: str, domains, n: int, timeout: float, send=None) -> list[dict]:
    """Truy vấn A lần lượt các miền; mẫu lỗi/timeout ghi value = timeout*1000 để không làm đẹp số liệu."""
    if send is None:
        from dnslib import DNSRecord

        def send(qname, host, port):
            DNSRecord.question(qname).send(host, port, timeout=timeout)
    host, _, port = resolver.partition(":")
    rows = []
    for i in range(1, n + 1):
        qname = domains[(i - 1) % len(domains)]
        t = time.perf_counter()
        try:
            send(qname, host, int(port or 53))
            ms = (time.perf_counter() - t) * 1000
        except OSError:
            ms = timeout * 1000
        rows.append(row("dns_ms", resolver, i, ms, "ms"))
    return rows


# ---- Chính sách ----

def base_policy(child_id: int, path: str | None) -> dict:
    if path:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    # Không có API đọc chính sách cho phụ huynh dạng JSON, nên mặc định đặt một chính sách mở.
    # shortcut: ghi đè luật của trẻ đó; chỉ chạy trên trẻ thử nghiệm, hoặc truyền --policy-json.
    return {"version": 0, "child_id": str(child_id), "schedule": [[True] * 48 for _ in range(7)],
            "quota_weekday_min": 600, "quota_weekend_min": 600}


VERSION_RE = re.compile(r"Phiên bản luật</dt>\s*<dd>\s*(\d+)")


def device_versions(html: str) -> list[int]:
    return [int(v) for v in VERSION_RE.findall(html)]


def sample_policy(client, child_id: int, n: int, timeout: float, poll: float, policy: dict) -> list[dict]:
    page = client.get(f"/parent/devices?child={child_id}")
    m = re.search(r'name="csrf" value="([^"]+)"', page.text)
    if not m:
        raise SystemExit("Không lấy được mã CSRF — đăng nhập chưa thành công?")
    headers = {"x-csrf-token": m.group(1)}
    rows = []
    for i in range(1, n + 1):
        policy["quota_weekday_min"] = 600 + i % 2  # đổi 1 phút mỗi mẫu để luôn có phiên bản mới
        t = time.monotonic()
        r = client.put(f"/policy/{child_id}", json=policy, headers=headers)
        r.raise_for_status()
        want = r.json()["version"]
        while time.monotonic() - t < timeout:
            vs = device_versions(client.get(f"/parent/devices?child={child_id}").text)
            if vs and min(vs) >= want:
                break
            time.sleep(poll)
        rows.append(row("policy_s", f"child{child_id}", i, time.monotonic() - t, "s"))
    return rows


def main(argv=None) -> None:
    sys.stdout.reconfigure(encoding="utf-8")  # console Windows mặc định cp1252, không in được tiếng Việt
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=Path("m4.csv"), help="tệp CSV (ghi nối tiếp)")
    ap.add_argument("-n", "--samples", type=int, default=30, help="số mẫu mỗi phép đo (≥ 30)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("proc", help="CPU/RAM của tiến trình agent")
    p.add_argument("--pid", type=int)
    p.add_argument("--name", default="ogk_agent", help="chuỗi có trong tên/dòng lệnh tiến trình")
    p.add_argument("--interval", type=float, default=1.0, help="giây mỗi mẫu CPU")
    p.add_argument("--label", default="idle", help="idle | peak")

    d = sub.add_parser("dns", help="độ trễ DNS p50/p95 theo từng resolver")
    d.add_argument("--resolver", action="append", default=None,
                   help="host[:port], lặp lại được; mặc định 127.0.0.1 (có agent) và 1.1.1.1 (không agent)")
    d.add_argument("--domains", nargs="+", default=list(SAFE_DOMAINS), help="chỉ dùng miền công khai, an toàn")
    d.add_argument("--timeout", type=float, default=2.0)

    q = sub.add_parser("policy", help="độ trễ áp chính sách dashboard → máy trẻ")
    q.add_argument("--server", default="https://127.0.0.1:8443")
    q.add_argument("--email", required=True)
    q.add_argument("--password", required=True)
    q.add_argument("--child", type=int, required=True, help="child_id (dùng trẻ thử nghiệm)")
    q.add_argument("--policy-json", help="chính sách gốc (JSON theo shared.schemas.Policy)")
    q.add_argument("--ca", help="tệp CA tự ký của lab; bỏ trống = dùng kho CA hệ thống")
    q.add_argument("--timeout", type=float, default=180.0, help="giây chờ tối đa mỗi mẫu")
    q.add_argument("--poll", type=float, default=0.5)
    a = ap.parse_args(argv)
    if a.samples < 30:
        print("Cảnh báo: đề yêu cầu tối thiểu 30 mẫu mỗi phép đo.")

    if a.cmd == "proc":
        import psutil
        rows = sample_proc(find_process(a.pid, a.name, psutil), a.samples, a.interval, a.label)
    elif a.cmd == "dns":
        rows = [r for res in (a.resolver or ["127.0.0.1", "1.1.1.1"])
                for r in sample_dns(res, a.domains, a.samples, a.timeout)]
    else:
        import httpx
        with httpx.Client(base_url=a.server, verify=a.ca or True, timeout=10) as c:
            r = c.post("/auth/login", data={"email": a.email, "password": a.password})
            if r.status_code != 303:
                raise SystemExit(f"Đăng nhập thất bại (HTTP {r.status_code})")
            rows = sample_policy(c, a.child, a.samples, a.timeout, a.poll, base_policy(a.child, a.policy_json))

    write_csv(a.out, rows)
    for (metric, label), s in summarize(rows).items():
        print(f"{metric:9} {label:16} n={s['n']:3} p50={s['p50']:.2f} p95={s['p95']:.2f} "
              f"mean={s['mean']:.2f} max={s['max']:.2f}")
    print(f"Đã ghi {len(rows)} dòng vào {a.out}")


if __name__ == "__main__":
    main()
