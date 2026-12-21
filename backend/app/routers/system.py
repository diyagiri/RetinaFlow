"""Health, model info, demo reset."""
from __future__ import annotations

from fastapi import APIRouter

from ..ai.engine import get_engine, set_engine
from ..config import settings
from ..demo.seed import reset_and_seed

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health():
    return {"ok": True}


@router.get("/model")
def model_info():
    return {**get_engine().info(), "site": settings.site_name}


@router.post("/demo/reset")
def demo_reset():
    """Wipe everything and reseed the simulated hospital (used by the Welcome screen)."""
    set_engine(None)  # pick up a newly installed model too
    return reset_and_seed()
