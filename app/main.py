from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api import router
from app.config import Settings, get_settings
from app.db import Database
from app.harness.runtime import HarnessRuntime
from app.seed import seed_domain_data


PROJECT_ROOT = Path(__file__).resolve().parents[1]
UI_ROOT = PROJECT_ROOT / "ui"


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or get_settings()
    logging.basicConfig(
        level=getattr(logging, resolved_settings.log_level.upper(), logging.INFO),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )

    database = Database(resolved_settings.database_url)
    database.create_schema()
    if resolved_settings.domain_backend == "local":
        seed_domain_data(database)
    runtime = HarnessRuntime(database, resolved_settings)

    app = FastAPI(
        title=resolved_settings.app_name,
        version="1.0.0",
        description="Airline customer-service multi-agent harness with approvals and durable runs.",
    )
    app.state.settings = resolved_settings
    app.state.database = database
    app.state.runtime = runtime

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(router)

    if UI_ROOT.exists():
        app.mount("/static", StaticFiles(directory=UI_ROOT), name="static")

        @app.get("/", include_in_schema=False)
        async def index() -> FileResponse:
            return FileResponse(UI_ROOT / "index.html")

    return app


app = create_app()
