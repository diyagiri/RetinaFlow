"""Pull new fundus photos from Orthanc (the open-source mini-PACS standing in for the hospital's PACS).

Orthanc keeps a change log; we read NewInstance entries after the last one we saw, download each
DICOM file and run it through the same intake as a direct upload.
"""
from __future__ import annotations

import httpx
from sqlalchemy.orm import Session

from ..config import settings

_last_change = 0


def poll_orthanc(db: Session) -> dict:
    global _last_change
    from ..services import ingest_dicom, log_integration

    if not settings.orthanc_url:
        return {"configured": False, "ingested": 0}
    base = settings.orthanc_url.rstrip("/")
    ingested, errors = 0, 0
    try:
        while True:
            r = httpx.get(f"{base}/changes", params={"since": _last_change, "limit": 100}, timeout=10)
            r.raise_for_status()
            body = r.json()
            for ch in body.get("Changes", []):
                if ch.get("ChangeType") == "NewInstance":
                    data = httpx.get(f"{base}/instances/{ch['ID']}/file", timeout=30).content
                    try:
                        ingest_dicom(db, data, via="Orthanc")
                        ingested += 1
                    except LookupError:
                        errors += 1
            _last_change = body.get("Last", _last_change)
            if body.get("Done", True):
                break
    except httpx.HTTPError as e:
        log_integration(db, "in", "PACS", "DICOM", "Orthanc poll", "error", f"Orthanc unreachable: {e.__class__.__name__}")
        return {"configured": True, "ingested": ingested, "error": str(e)}
    return {"configured": True, "ingested": ingested, "unmatched": errors}
