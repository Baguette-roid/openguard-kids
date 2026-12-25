"""Dữ liệu demo: 1 admin, 1 phụ huynh, 2 trẻ, 2 thiết bị, sự kiện 7 ngày, yêu cầu và nhật ký.

Chạy (từ thư mục gốc, sau `alembic upgrade head`):  $env:PYTHONPATH=".;server" ; python server/seed.py
Chỉ dùng tên miền công khai, an toàn hoặc miền .example (quy định của đề).
"""
import os
import random
import sys
import time
import uuid

from app.db import SessionLocal
from app.models import AuditLog, Child, ChildRequest, Device, EventRow, Parent, PolicyRow
from app.routers.enroll import issue_tokens
from app.routers.policy import default_policy
from app.security import hash_password, new_secret

PW = os.getenv("OGK_SEED_PW", "DemoPassword123")  # deploy-vps.sh đặt mật khẩu ngẫu nhiên
APPS = [("scratch.exe", 25), ("chrome.exe", 18), ("winword.exe", 9), ("mspaint.exe", 6), ("minecraft.exe", 10)]
DOMAINS = ["khanacademy.org", "wikipedia.org", "olm.vn", "youtube.com", "vnexpress.net", "example.org"]
BLOCKED = ["mangxahoi.example", "trochoi.example"]


def main():
    sys.stdout.reconfigure(encoding="utf-8")  # console Windows mặc định cp1252
    rnd = random.Random(7)
    with SessionLocal() as db:
        if db.query(Parent).count():
            print("CSDL đã có dữ liệu, bỏ qua.")
            return
        admin = Parent(email="admin@demo.local", pw_hash=hash_password(PW), role="admin", display_name="Quản trị")
        mom = Parent(email="phuhuynh@demo.local", pw_hash=hash_password(PW), display_name="Mẹ")
        mom.children = [Child(name="Na", birth_year=2016), Child(name="Bin", birth_year=2018)]
        db.add_all([admin, mom])
        db.flush()

        tokens = []
        for child, host in zip(mom.children, ["NA-LAPTOP", "PC-PHONGKHACH"]):
            d = Device(child_id=child.id, fingerprint=uuid.uuid4().hex, hostname=host, secret_hash="", policy_key=new_secret())
            db.add(d)
            db.flush()
            tokens.append((host, issue_tokens(d)))
            p = default_policy(child).model_copy(update={"version": 1, "quota_weekday_min": 90,
                                                         "blocked_domains": ["mangxahoi.example"]})
            db.add(PolicyRow(child_id=child.id, version=1, body=p.model_dump_json()))
            db.add(AuditLog(child_id=child.id, actor="Mẹ · phuhuynh@demo.local", ip="192.168.1.20",
                            action="Hạn mức ngày thường", old_value="60 phút", new_value="90 phút"))

            now = int(time.time())
            for day in range(7):
                base = now - day * 86400 - 3600
                for name, mins in APPS:
                    db.add(EventRow(idem_key=uuid.uuid4().hex, ts=base, device_id=d.id, child_id=child.id,
                                    type="app_stop", subject=name, duration_sec=rnd.randint(mins // 2, mins) * 60,
                                    policy_id=1))
                for dom in rnd.sample(DOMAINS, 4):
                    for _ in range(rnd.randint(1, 6)):
                        db.add(EventRow(idem_key=uuid.uuid4().hex, ts=base, device_id=d.id, child_id=child.id,
                                        type="domain_query", subject=dom, policy_id=1))
                db.add(EventRow(idem_key=uuid.uuid4().hex, ts=base, device_id=d.id, child_id=child.id,
                                type="blocked_domain", subject=rnd.choice(BLOCKED), policy_id=1))

        na = mom.children[0]
        db.add_all([ChildRequest(child_id=na.id, kind="more_time", note="Con đang làm dở bài Scratch."),
                    ChildRequest(child_id=na.id, kind="unblock", subject="trochoi.example",
                                 note="Cô giao bài trên trang này.")])
        db.commit()

    print(f"Phụ huynh: phuhuynh@demo.local / {PW}   Admin: admin@demo.local / {PW}")
    for host, t in tokens:
        print(f"{host}: device_id={t.device_id} access_token={t.access_token} (hạn 15 phút) refresh_token={t.refresh_token}")


if __name__ == "__main__":
    main()
