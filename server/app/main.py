import asyncio
from contextlib import asynccontextmanager
import os

from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .config import COOKIE_SECURE
from .crypto import aes
from .db import SessionLocal

MAX_BODY = 1024 * 1024  # lô 500 sự kiện chỉ ~200 KB
from .deps import LoginRequired
from .routers import audit, auth, children, commands, enroll, events, heartbeat, pages, policy, reports, requests
from .routers.children import purge
from .templating import DASHBOARD


async def purge_daily():
    while True:
        try:
            with SessionLocal() as db:
                purge(db)
        except Exception:
            pass
        await asyncio.sleep(24 * 3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(purge_daily())
    yield
    task.cancel()


def create_app() -> FastAPI:
    aes()  # thiếu OGK_DATA_KEY thì dừng ngay, không chạy với dữ liệu không mã hóa
    dev_docs = os.getenv("OGK_DEV_DOCS", "0") == "1"
    app = FastAPI(
        title="OGK-Server",
        lifespan=lifespan,
        docs_url="/docs" if dev_docs else None,
        redoc_url="/redoc" if dev_docs else None,
        openapi_url="/openapi.json" if dev_docs else None,
    )

    @app.middleware("http")
    async def body_limit(request: Request, call_next):
        # shortcut: chỉ xét Content-Length, body chunked không có header này lọt qua; cần thì đặt giới hạn ở reverse proxy
        if int(request.headers.get("content-length") or 0) > MAX_BODY:
            return PlainTextResponse("Yêu cầu quá lớn", 413)
        return await call_next(request)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'",
        )
        if not request.url.path.startswith("/static/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        if COOKIE_SECURE:
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        return resp

    for r in (auth, enroll, policy, events, heartbeat, commands, requests, reports, audit, children, pages):
        app.include_router(r.router)
    app.mount("/static", StaticFiles(directory=DASHBOARD / "static"), name="static")

    @app.exception_handler(LoginRequired)
    def to_login(request: Request, exc: LoginRequired):
        return RedirectResponse("/login", 303)

    @app.get("/health")
    def health():
        return {"ok": True}

    return app


app = create_app()
