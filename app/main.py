from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from .config import get_settings
from .db import get_engine
from .routers import (
    auth,
    caller,
    desks,
    display,
    kiosk,
    services,
    settings,
    tickets,
    users,
)


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_settings()
    get_engine()
    yield


def create_app() -> FastAPI:
    s = get_settings()
    app = FastAPI(
        title="Queue Management — Admin API",
        version="0.1.0",
        lifespan=lifespan,
    )
    # Allow explicit origins from env, plus any localhost / 127.0.0.1 / RFC1918
    # private network IP for development from phones/tablets on the same LAN.
    private_lan_regex = (
        r"^https?://("
        r"localhost|127\.0\.0\.1"
        r"|10(\.\d{1,3}){3}"
        r"|192\.168(\.\d{1,3}){2}"
        r"|172\.(1[6-9]|2\d|3[01])(\.\d{1,3}){2}"
        r")(:\d{1,5})?$"
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[o.strip() for o in s.cors_origins.split(",") if o.strip()],
        allow_origin_regex=private_lan_regex,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(auth.router)
    app.include_router(caller.router)
    app.include_router(display.router)
    app.include_router(kiosk.router)
    app.include_router(services.router)
    app.include_router(desks.router)
    app.include_router(tickets.router)
    app.include_router(users.router)
    app.include_router(settings.router)

    @app.get("/health", tags=["health"])
    def health():
        return {"ok": True}

    return app


app = create_app()
