import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .crypto import aes
from .db import SessionLocal
from .deps import LoginRequired
from .routers import audit, auth, children, commands, enroll, events, heartbeat, pages, policy, reports, requests
from .routers.children import purge
from .templating import DASHBOARD


async def purge_daily():
    while True:
        with SessionLocal() as db:
            purge(db)
        await asyncio.sleep(24 * 3600)


@asynccontextmanager
async def lifespan(app: FastAPI):
    task = asyncio.create_task(purge_daily())
    yield
    task.cancel()


def create_app() -> FastAPI:
    aes()  # thiếu OGK_DATA_KEY thì dừng ngay, không chạy với dữ liệu không mã hóa
    app = FastAPI(title="OGK-Server", lifespan=lifespan)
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
