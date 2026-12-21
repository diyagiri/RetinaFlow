"""Settings from environment variables, with defaults that work on a laptop with no setup."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BACKEND_DIR.parent


def _path(name: str, default: Path) -> Path:
    return Path(os.environ.get(name, str(default))).resolve()


@dataclass
class Settings:
    database_url: str = field(default_factory=lambda: os.environ.get(
        "RETINAFLOW_DATABASE_URL", f"sqlite:///{BACKEND_DIR / 'retinaflow.db'}"))
    storage_dir: Path = field(default_factory=lambda: _path("RETINAFLOW_STORAGE", BACKEND_DIR / "storage"))
    model_dir: Path = field(default_factory=lambda: _path("RETINAFLOW_MODEL_DIR", BACKEND_DIR / "model"))
    demo_images_dir: Path = field(default_factory=lambda: _path(
        "RETINAFLOW_DEMO_IMAGES", REPO_DIR / "simulation" / "demo_images"))
    frontend_dist: Path = field(default_factory=lambda: _path("RETINAFLOW_FRONTEND_DIST", REPO_DIR / "frontend" / "dist"))
    # optional stand-ins for hospital systems (docker compose starts them)
    fhir_base_url: str = field(default_factory=lambda: os.environ.get("FHIR_BASE_URL", ""))
    orthanc_url: str = field(default_factory=lambda: os.environ.get("ORTHANC_URL", ""))
    site_name: str = field(default_factory=lambda: os.environ.get("RETINAFLOW_SITE", "District Hospital, Madurai (simulated)"))
    seed_on_start: bool = field(default_factory=lambda: os.environ.get("RETINAFLOW_SEED", "1") == "1")
    # workflow rules (from the product spec)
    reminder_after_days: int = 7
    overdue_after_days: int = 14


settings = Settings()
