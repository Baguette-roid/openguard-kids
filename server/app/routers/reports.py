"""F3: báo cáo dùng chung cho phụ huynh và trẻ (NT5: trẻ xem cùng số liệu).

Quy ước (ghi trong docs/API_CONTRACT.md):
- Phút dùng máy theo ngày = tổng duration_sec của sự kiện app_stop (agent chỉ tính ứng dụng ở cửa sổ trước).
- Hôm nay = số used_sec lớn nhất mà các máy của trẻ báo qua heartbeat trong ngày (đã trừ lúc khóa/idle),
  nếu chưa có heartbeat thì dùng tổng app_stop.
- Tên miền xếp theo số lượt domain_query.
"""
import csv
import io
import math
from collections import Counter
from datetime import datetime, time, timedelta

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from ..config import TZ
from ..db import get_db
from ..deps import any_session, owned_child
from ..labels import DAYS_SHORT
from ..models import Child, EventRow, WebSession, now
from .policy import domain_category, explain_block, latest_policy

router = APIRouter(prefix="/reports", tags=["reports"])
BLOCK_TYPES = ("blocked_app", "blocked_domain")
ALERT_LABELS = {
    "clock_tamper": "Phát hiện chỉnh đồng hồ hệ thống",
    "uninstall": "Có thao tác gỡ cài đặt ứng dụng",
    "tray_missing": "Biểu tượng khay hệ thống bị tắt",
    "offline_fail_open": "Thiết bị mất kết nối máy chủ quá hạn ngày dự phòng",
}


def _csv_safe(v: object) -> str:
    s = str(v)
    return "'" + s if s.startswith(("=", "+", "-", "@", "\t", "\r")) else s


def build_report(db: Session, child: Child, days: int = 7) -> dict:
    today = datetime.now(TZ).date()
    start = today - timedelta(days=days - 1)
    start_ts = int(datetime.combine(start, time(), TZ).timestamp())
    today_ts = int(datetime.combine(today, time(), TZ).timestamp())
    rows = (db.query(EventRow.ts, EventRow.type, EventRow.subject, EventRow.duration_sec)
            .filter(EventRow.child_id == child.id, EventRow.ts >= start_ts).all())
    policy = latest_policy(db, child)

    per_day, apps_w, apps_t, dom_w, dom_t, blocks_today, blocked_week, alerts = (
        Counter(), Counter(), Counter(), Counter(), Counter(), [], 0, []
    )
    for ts, typ, subject, dur in rows:
        day, is_today = datetime.fromtimestamp(ts, TZ).date(), ts >= today_ts
        if typ == "app_stop":
            per_day[day] += dur
            apps_w[subject] += dur
            if is_today:
                apps_t[subject] += dur
        elif typ == "domain_query":
            dom_w[subject] += 1
            if is_today:
                dom_t[subject] += 1
        elif typ in BLOCK_TYPES:
            blocked_week += 1
            if is_today:
                blocks_today.append(dict(subject=subject, at=datetime.fromtimestamp(ts, TZ).strftime("%H:%M"),
                                         reason=explain_block(policy, subject)))
        elif typ in ("clock_tamper", "agent_status"):
            key = "clock_tamper" if typ == "clock_tamper" else subject
            alerts.append(dict(type=typ, subject=subject,
                               label=ALERT_LABELS.get(key, f"Cảnh báo hệ thống: {subject}"),
                               at=datetime.fromtimestamp(ts, TZ).strftime("%d/%m %H:%M")))

    devices = [d for d in child.devices if not d.revoked]
    used_most = max((d for d in devices if d.used_day == today.isoformat()),
                    key=lambda d: (d.used_sec, d.bonus_sec), default=None)
    used_today = (used_most.used_sec if used_most else per_day[today]) // 60

    def quota(d):
        base = policy.quota_weekend_min if d.weekday() >= 5 else policy.quota_weekday_min
        return base + (used_most.bonus_sec // 60 if used_most and d == today else 0)

    # Máy đang nối thì tin trạng thái agent báo (phụ huynh có thể đã mở khóa ngoài lịch); mất nối thì xét theo lịch.
    t = datetime.now(TZ)
    in_schedule = policy.schedule[t.weekday()][t.hour * 2 + t.minute // 30]
    online = [d for d in devices if d.online]
    shut = any(d.locked for d in online) if online else not in_schedule
    limit_today = quota(today)
    if not in_schedule and not shut:  # đang mở thêm ngoài lịch: chỉ còn tới lúc hết giờ mở thêm
        open_sec = max((d.open_sec - (now() - d.last_seen).total_seconds() for d in online if d.open_sec), default=None)
        if open_sec is not None:
            limit_today = min(limit_today, used_today + max(0, math.ceil(open_sec / 60)))
    closed = "" if not shut or used_today >= quota(today) else "parent" if in_schedule else "schedule"
    week = []
    for i in range(days):
        d = start + timedelta(days=i)
        week.append(dict(label="Hôm nay" if d == today else DAYS_SHORT[d.weekday()],
                         used=used_today if d == today else per_day[d] // 60, quota=quota(d)))

    def top(c: Counter, minutes: bool, n=10):
        return [dict(name=k, value=v // 60 if minutes else v, group=domain_category(k) if not minutes else None)
                for k, v in c.most_common(n)]

    return dict(child_id=child.id, used_today_min=used_today, quota_today_min=limit_today,
                locked=any(d.locked for d in devices), closed=closed, week=week,
                apps_week=top(apps_w, True), apps_today=top(apps_t, True),
                domains_week=top(dom_w, False), domains_today=top(dom_t, False),
                blocked_week=blocked_week, blocks_today=blocks_today,
                alerts=alerts[-10:][::-1], rule_author=policy.rule_author)


@router.get("/{child_id}")
def report(child_id: int, s: WebSession = Depends(any_session), db: Session = Depends(get_db)):
    return build_report(db, owned_child(db, s, child_id))


@router.get("/{child_id}/week.csv")
def report_csv(child_id: int, request: Request, s: WebSession = Depends(any_session), db: Session = Depends(get_db)):
    r = build_report(db, owned_child(db, s, child_id))
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["muc", "ten", "gia_tri"])
    w.writerows(("ngay", _csv_safe(d["label"]), d["used"]) for d in r["week"])
    w.writerows(("ung_dung_phut", _csv_safe(a["name"]), a["value"]) for a in r["apps_week"])
    w.writerows(("ten_mien_luot", _csv_safe(a["name"]), a["value"]) for a in r["domains_week"])
    w.writerow(("so_lan_chan", "", r["blocked_week"]))
    return Response("\ufeff" + buf.getvalue(), media_type="text/csv; charset=utf-8",  # BOM để Excel đọc đúng dấu
                    headers={"Content-Disposition": f'attachment; filename="bao-cao-tuan-{child_id}.csv"'})
