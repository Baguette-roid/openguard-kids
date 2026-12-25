"""Đổi địa chỉ máy chủ (mạng khác, chuyển sang VPS) không được làm máy đã ghép mất kết nối."""
import sys
from pathlib import Path

import pytest
from cryptography import x509

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))
import make_certs


def test_new_address_keeps_pin(tmp_path, monkeypatch):
    monkeypatch.setattr(make_certs, "OUT", tmp_path)
    cert = lambda: x509.load_pem_x509_certificate((tmp_path / "server.pem").read_bytes())

    def covers(ip):
        with pytest.raises(SystemExit) as e:
            make_certs.main(["--check", ip])
        return e.value.code == 0

    make_certs.main(["192.168.1.10"])
    before = make_certs.pin(cert())
    assert covers("192.168.1.10") and not covers("203.0.113.10")
    make_certs.main(["203.0.113.10", "192.168.1.10"])
    assert covers("203.0.113.10") and covers("192.168.1.10") and make_certs.pin(cert()) == before
