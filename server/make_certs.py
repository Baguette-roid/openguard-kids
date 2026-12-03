"""Tạo CA tự ký + chứng chỉ máy chủ cho phòng lab (F5: TLS 1.2+, agent ghim chứng chỉ).

    python server/make_certs.py [IP_LAN ...]     -> certs/ca.pem, certs/server.pem, certs/server.key

In ra SHA-256 của khóa công khai máy chủ để agent ghim (A7). Thư mục certs/ nằm trong .gitignore.
"""
import base64
import datetime as dt
import hashlib
import ipaddress
import sys
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

OUT = Path(__file__).resolve().parents[1] / "certs"


def _name(cn: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.ORGANIZATION_NAME, "OpenGuard Kids Lab"),
                      x509.NameAttribute(NameOID.COMMON_NAME, cn)])


def main(ips: list[str]) -> None:
    OUT.mkdir(exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca = (x509.CertificateBuilder().subject_name(_name("OGK Lab CA")).issuer_name(_name("OGK Lab CA"))
          .public_key(ca_key.public_key()).serial_number(x509.random_serial_number())
          .not_valid_before(now).not_valid_after(now + dt.timedelta(days=365))
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .sign(ca_key, hashes.SHA256()))

    key = ec.generate_private_key(ec.SECP256R1())
    san = [x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
           *(x509.IPAddress(ipaddress.ip_address(ip)) for ip in ips)]
    cert = (x509.CertificateBuilder().subject_name(_name("ogk-server")).issuer_name(ca.subject)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now).not_valid_after(now + dt.timedelta(days=365))
            .add_extension(x509.SubjectAlternativeName(san), critical=False)
            .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(ca_key, hashes.SHA256()))

    (OUT / "ca.pem").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (OUT / "server.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    (OUT / "server.key").write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                                       serialization.NoEncryption()))
    try:
        import os
        os.chmod(OUT / "server.key", 0o600)
    except OSError:
        pass
    spki = key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    pin = base64.b64encode(hashlib.sha256(spki).digest()).decode()
    print(f"Đã tạo {OUT}\\{{ca.pem, server.pem, server.key}}\nPin SHA-256 (SPKI, base64) cho agent: {pin}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main(sys.argv[1:])
