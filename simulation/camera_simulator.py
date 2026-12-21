"""Fundus camera simulator: photographs today's patients by sending DICOM files, like a real camera.

Gets today's screening list from RetinaFlow, wraps a demo photo per eye in a DICOM Ophthalmic
Photography object carrying the patient's MRN and eye, and sends it either
  --to orthanc     to the Orthanc PACS (RetinaFlow picks it up from there, as in a hospital), or
  --to retinaflow  straight to RetinaFlow's DICOM endpoint.

    python simulation/camera_simulator.py --patients 3
    python simulation/camera_simulator.py --to orthanc --orthanc http://localhost:8042 --patients 5 --interval 10
"""
from __future__ import annotations

import argparse
import random
import sys
import time
from pathlib import Path

import httpx
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
from app.integration.dicom import build_fundus_dicom  # noqa: E402


def photos(folder: Path) -> list[Path]:
    files = sorted(p for p in folder.glob("*.jpg") if not p.name.startswith("simulated_failure"))
    if not files:
        raise SystemExit(f"no photos in {folder}; run python simulation/fetch_demo_images.py first")
    return files


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--api", default="http://localhost:8000")
    ap.add_argument("--to", choices=["retinaflow", "orthanc"], default="retinaflow")
    ap.add_argument("--orthanc", default="http://localhost:8042")
    ap.add_argument("--patients", type=int, default=3)
    ap.add_argument("--interval", type=float, default=2.0, help="seconds between patients")
    ap.add_argument("--photos", type=Path, default=ROOT / "simulation" / "demo_images")
    ap.add_argument("--failure-rate", type=float, default=0.05, help="share of photos sent blurred")
    args = ap.parse_args()

    pool = photos(args.photos)
    failures = sorted(args.photos.glob("simulated_failure_*.jpg"))
    pending = httpx.get(f"{args.api}/api/capture/today", timeout=20).json()["pending"]
    waiting = [c for c in pending if c["status"] == "ordered"][: args.patients]
    if not waiting:
        print("nobody waiting for photos; reset the demo or add a walk-in patient")
        return
    for c in waiting:
        p = c["patient"]
        for eye in ("R", "L"):
            src = random.choice(failures) if failures and random.random() < args.failure_rate else random.choice(pool)
            dcm = build_fundus_dicom(Image.open(src), p["mrn"], p["name"], eye)
            if args.to == "orthanc":
                r = httpx.post(f"{args.orthanc}/instances", content=dcm, timeout=30)
            else:
                r = httpx.post(f"{args.api}/api/integration/dicom", content=dcm, timeout=60,
                               headers={"Content-Type": "application/dicom"})
            print(f"{p['name']:24s} {eye}  {src.name:28s} -> {args.to}: {r.status_code} {r.text[:80]}")
        httpx.post(f"{args.api}/api/screenings/{c['id']}/submit", timeout=20) if args.to == "retinaflow" else None
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
