"""Integration console: DICOM in from the camera / PACS, FHIR out to the hospital record system."""
from __future__ import annotations

import random

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from PIL import Image as PILImage
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import services
from ..config import settings
from ..db import get_db
from ..integration import fhir
from ..integration.dicom import build_fundus_dicom
from ..integration.orthanc import poll_orthanc
from ..models import IntegrationEvent, Patient, Screening
from .workflow import case_view

router = APIRouter(prefix="/api/integration", tags=["integration"])


def _reachable(url: str, path: str) -> bool:
    if not url:
        return False
    try:
        return httpx.get(url.rstrip("/") + path, timeout=3).status_code < 500
    except httpx.HTTPError:
        return False


@router.get("/status")
def status():
    return {
        "fhir": {"configured": bool(settings.fhir_base_url), "url": settings.fhir_base_url,
                 "reachable": _reachable(settings.fhir_base_url, "/metadata")},
        "orthanc": {"configured": bool(settings.orthanc_url), "url": settings.orthanc_url,
                    "reachable": _reachable(settings.orthanc_url, "/system")},
    }


@router.get("/events")
def events(limit: int = 60, db: Session = Depends(get_db)):
    rows = db.scalars(select(IntegrationEvent).order_by(IntegrationEvent.at.desc()).limit(limit))
    return [{"id": e.id, "at": e.at.isoformat(), "direction": e.direction, "system": e.system, "standard": e.standard,
             "kind": e.kind, "status": e.status, "summary": e.summary} for e in rows]


@router.get("/events/{eid}")
def event(eid: int, db: Session = Depends(get_db)):
    e = db.get(IntegrationEvent, eid)
    if e is None:
        raise HTTPException(404)
    return {"id": e.id, "at": e.at.isoformat(), "summary": e.summary, "payload": e.payload}


@router.post("/dicom")
async def receive_dicom(request: Request, db: Session = Depends(get_db)):
    """Minimal STOW-style endpoint: POST one DICOM file as the request body (application/dicom)."""
    data = await request.body()
    try:
        img = services.ingest_dicom(db, data, via="STOW")
    except LookupError as e:
        db.commit()
        raise HTTPException(404, str(e)) from e
    except Exception as e:  # malformed DICOM
        raise HTTPException(400, f"not a readable DICOM image: {e}") from e
    db.commit()
    return {"screening_id": img.screening_id, "eye": img.eye, "quality": img.quality_label}


@router.post("/replay-camera")
def replay_camera(n: int = 3, db: Session = Depends(get_db)):
    """Camera simulator inside the app: for up to n of today's orders, send both eyes as DICOM through the
    same intake path a real camera would use, then send the case to grading."""
    from ..demo.seed import PhotoPool, worse_eye_grade

    rng = random.Random()
    pool = PhotoPool(rng)
    pending = db.scalars(select(Screening).where(Screening.status == "ordered").order_by(Screening.created_at)).all()
    done = []
    for s in pending[:n]:
        p: Patient = s.patient
        worse = worse_eye_grade(rng, p)
        for eye in ("R", "L"):
            grade = worse if eye == "R" else max(0, worse - rng.choice([0, 1]))
            src = pool.pick(None if rng.random() < 0.06 else grade)
            data = build_fundus_dicom(PILImage.open(src), p.mrn, p.name, eye)
            services.ingest_dicom(db, data, via="camera simulator")
        services.submit_for_grading(db, s)
        done.append(case_view(s))
    db.commit()
    return {"sent": len(done), "cases": done}


@router.post("/poll-orthanc")
def poll(db: Session = Depends(get_db)):
    res = poll_orthanc(db)
    db.commit()
    return res


@router.post("/sync-orders")
def sync_orders(db: Session = Depends(get_db)):
    """Pull open screening orders (FHIR ServiceRequest) from the hospital record server."""
    if not settings.fhir_base_url:
        raise HTTPException(400, "FHIR_BASE_URL is not set")
    created = 0
    for o in fhir.fetch_open_orders():
        order, pat = o["order"], o["patient"]
        if pat is None or db.scalar(select(Screening).where(Screening.order_ref == order["id"])):
            continue
        mrn = next((i["value"] for i in pat.get("identifier", []) if i.get("system") == fhir.MRN_SYSTEM),
                   f"FHIR{pat['id']}")
        p = db.scalar(select(Patient).where(Patient.mrn == mrn))
        if p is None:
            p = services_patient_from_fhir(pat, mrn)
            db.add(p)
            db.flush()
        db.add(Screening(patient_id=p.id, site=settings.site_name, source="order", order_ref=order["id"],
                         status="ordered"))
        services.log_integration(db, "in", "EHR", "FHIR R4", "ServiceRequest (screening order)", "ok",
                                 f"Screening order {order['id']} for {p.name} ({mrn})", order)
        created += 1
    db.commit()
    return {"orders_created": created}


def services_patient_from_fhir(pat: dict, mrn: str) -> Patient:
    from datetime import date

    name = pat.get("name", [{}])[0]
    text = name.get("text") or " ".join(name.get("given", []) + [name.get("family", "")]).strip()
    phone = next((t["value"] for t in pat.get("telecom", []) if t.get("system") == "phone"), "+91 9000000000")
    return Patient(mrn=mrn, name=text or "Unknown", sex={"female": "F", "male": "M"}.get(pat.get("gender"), "U"),
                   birth_date=date.fromisoformat(pat.get("birthDate", "1970-01-01")), phone=phone, language="en",
                   fhir_id=pat["id"], diabetes_type="T2", diabetes_years=5)


@router.post("/resend/{sid}")
def resend(sid: int, db: Session = Depends(get_db)):
    s = db.get(Screening, sid)
    if s is None or s.status != "signed":
        raise HTTPException(409, "only signed screenings can be sent")
    pdf = settings.storage_dir / "reports" / f"screening_{s.id}.pdf"
    ev = services.push_report(db, s, pdf)
    db.commit()
    return {"status": ev.status, "summary": ev.summary}
