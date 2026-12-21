"""FastAPI app. Serves the API under /api and the built React frontend (frontend/dist) at /.

    uvicorn app.main:app --reload --port 8000
"""
from __future__ import annotations

import asyncio
import contextlib
import logging

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select

from .config import settings
from .db import SessionLocal, init_db
from .models import Patient
from .routers import integration, program, system, workflow

log = logging.getLogger("retinaflow")


async def _orthanc_loop() -> None:
    from .integration.orthanc import poll_orthanc
    while True:
        await asyncio.sleep(5)
        try:
            with SessionLocal() as db:
                if poll_orthanc(db).get("ingested"):
                    db.commit()
        except Exception as e:  # keep polling; show problems in the console instead of crashing
            log.warning("orthanc poll failed: %s", e)


@contextlib.asynccontextmanager
async def lifespan(app: FastAPI):
    settings.storage_dir.mkdir(parents=True, exist_ok=True)
    init_db()
    with SessionLocal() as db:
        empty = db.scalar(select(func.count()).select_from(Patient)) == 0
    if empty and settings.seed_on_start:
        from .demo.seed import reset_and_seed
        log.info("seeding demo hospital: %s", reset_and_seed())
    task = asyncio.create_task(_orthanc_loop()) if settings.orthanc_url else None
    yield
    if task:
        task.cancel()


app = FastAPI(title="RetinaFlow API", version="0.1.0", lifespan=lifespan,
              description="Diabetic eye screening workflow prototype. Synthetic data only.")
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
                   allow_methods=["*"], allow_headers=["*"])
for r in (system.router, workflow.router, program.router, integration.router):
    app.include_router(r)

if settings.frontend_dist.exists():
    app.mount("/assets", StaticFiles(directory=settings.frontend_dist / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        f = settings.frontend_dist / path
        if path and f.is_file():
            return FileResponse(f)
        return FileResponse(settings.frontend_dist / "index.html")
