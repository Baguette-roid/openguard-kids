import csv

from tools.measure_m4 import all_latest, percentile, sample_dns, sample_proc, summarize, write_csv


def test_percentile_nearest_rank():
    v = list(range(1, 101))
    assert percentile(v, 50) == 50 and percentile(v, 95) == 95 and percentile([7.0], 95) == 7.0


def test_csv_append_and_summary(tmp_path):
    out = tmp_path / "m4.csv"
    rows = sample_dns("127.0.0.1:5353", ["example.com"], 30, 1.0, send=lambda *a: None)
    write_csv(out, rows[:10])
    write_csv(out, rows[10:])  # ghi nối tiếp không lặp header
    back = list(csv.DictReader(out.open(encoding="utf-8")))
    assert len(back) == 30 and back[0]["metric"] == "dns_ms"
    s = summarize(back)[("dns_ms", "127.0.0.1:5353")]
    assert s["n"] == 30 and s["p50"] <= s["p95"]


def test_dns_timeout_counts_as_slow():
    def fail(*a):
        raise TimeoutError
    assert {r["value"] for r in sample_dns("1.1.1.1", ["example.org"], 3, 2.0, send=fail)} == {2000.0}


def test_proc_and_version_parse():
    class FakeProc:
        def cpu_percent(self, interval):
            return 1.5

        def memory_info(self):
            return type("M", (), {"rss": 50 * 2**20})()
    rows = sample_proc(FakeProc(), 30, 0, "idle")
    assert summarize(rows)[("rss", "idle")]["p95"] == 50.0
    assert all_latest("<dd>Đã có luật mới nhất</dd>")
    assert not all_latest("<dd>Đã có luật mới nhất</dd><dd>Chưa nhận luật mới nhất</dd>")
    assert not all_latest("")
