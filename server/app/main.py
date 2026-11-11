from fastapi import FastAPI

from .db import Base, engine
from fastapi.staticfiles import StaticFiles

from .routers import audit, auth, commands, enroll, events, heartbeat, pages, policy, reports


def create_app() -> FastAPI:
    Base.metadata.create_all(engine)  # TODO(An): chuyển sang Alembic migration
    app = FastAPI(title="OGK-Server")
    for r in (auth, enroll, policy, events, heartbeat, commands, reports, audit, pages):
        app.include_router(r.router)
    app.mount("/static", StaticFiles(directory=pages.DASHBOARD / "static"), name="static")

    @app.get("/health")
    def health():
        return {"ok": True}

    return app


app = create_app()
