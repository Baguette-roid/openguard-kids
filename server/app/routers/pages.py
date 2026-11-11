"""Trang HTML cho phụ huynh và trẻ (Jinja2). Hiện chạy bằng dữ liệu mẫu trong demo_data."""
from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import RedirectResponse
from fastapi.templating import Jinja2Templates

from .. import demo_data as demo

DASHBOARD = Path(__file__).resolve().parents[3] / "dashboard"
templates = Jinja2Templates(directory=DASHBOARD / "templates")
router = APIRouter(include_in_schema=False)


def page(request: Request, name: str, **ctx):
    child = demo.child(request.query_params.get("child"))
    return templates.TemplateResponse(request, name, {
        "child": child, "children": demo.CHILDREN, "demo": demo,
        "left_min": max(0, child["quota_min"] - child["used_min"]),
        "saved": "saved" in request.query_params, **ctx})


@router.get("/")
def home():
    return RedirectResponse("/parent")


@router.get("/login")
def login(request: Request):
    return page(request, "login.html")


@router.get("/parent")
def overview(request: Request):
    return page(request, "parent/overview.html", active="overview")


@router.get("/parent/rules")
def rules(request: Request):
    return page(request, "parent/rules.html", active="rules")


@router.get("/parent/requests")
def requests_(request: Request):
    return page(request, "parent/requests.html", active="requests")


@router.get("/parent/audit")
def audit(request: Request):
    return page(request, "parent/audit.html", active="audit")


@router.get("/parent/devices")
def devices(request: Request):
    return page(request, "parent/devices.html", active="devices")


@router.get("/child")
def child_today(request: Request):
    return page(request, "child/today.html", active="today")


@router.get("/child/privacy")
def child_privacy(request: Request):
    return page(request, "child/privacy.html", active="privacy")


@router.get("/child/log")
def child_log(request: Request):
    return page(request, "child/log.html", active="log")


@router.get("/blocked")
def blocked(request: Request, subject: str = "mangxahoi.example"):
    return page(request, "blocked.html", subject=subject[:253], block=demo.BLOCKS_TODAY[0])


@router.post("/preview-save")
def preview_save(next: str = "/parent", child: int = 1):
    # shortcut: mọi form đều về đây và KHÔNG lưu gì; thay từng form bằng endpoint thật (có CSRF) khi xong S1–S8.
    if not next.startswith("/") or next.startswith("//") or "\\" in next:  # chống open redirect
        next = "/parent"
    return RedirectResponse(f"{next}?child={child}&saved=1", 303)
