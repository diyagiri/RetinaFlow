"""Technician capture, doctor worklist and case review, patient report."""
from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from .. import services
from ..ai.engine import GRADE_NAMES, URGENCY_LABEL
from ..config import settings
from ..db import get_db
from ..models import Image, Message, Patient, Screening

router = APIRouter(prefix="/api", tags=["workflow"])


def actor(x_user: str | None = Header(default=None), x_role: str | None = Header(default=None)) -> tuple[str, str]:
    return x_user or "Demo user", x_role or "demo"


def get_screening(db: Session, sid: int) -> Screening:
    s = db.get(Screening, sid)
    if s is None:
        raise HTTPException(404, "screening not found")
    return s


def image_view(i: Image) -> dict:
    return {"id": i.id, "eye": i.eye, "accepted": i.accepted, "source": i.source, "uploaded_at": i.uploaded_at.isoformat(),
            "quality_label": i.quality_label, "quality_score": i.quality_score, "quality_issues": i.quality_issues,
            "ai": i.ai, "url": f"/api/images/{i.id}/file", "heatmap_url": f"/api/images/{i.id}/heatmap"}


def patient_view(p: Patient) -> dict:
    return {"id": p.id, "mrn": p.mrn, "name": p.name, "sex": p.sex, "age": p.age, "phone": p.phone,
            "language": p.language, "village": p.village, "diabetes_type": p.diabetes_type,
            "diabetes_years": p.diabetes_years, "hba1c": p.hba1c}


def case_view(s: Screening) -> dict:
    out = services.summarize_screening(s)
    out["patient"] = patient_view(s.patient)
    out["images"] = [image_view(i) for i in s.images]
    out["prefilled"] = services.prefilled(s) if s.accepted_images() else None
    out["signed"] = None
    if s.status == "signed":
        out["signed"] = {"by": s.signed_by, "at": s.signed_at.isoformat(), "final_grade_left": s.final_grade_left,
                         "final_grade_right": s.final_grade_right, "final_dme": s.final_dme,
                         "final_ungradable": s.final_ungradable, "referral_urgency": s.referral_urgency,
                         "referral_label": URGENCY_LABEL.get(s.referral_urgency or "", ""),
                         "agreed_with_ai": s.agreed_with_ai, "override_reason": s.override_reason,
                         "note": s.doctor_note, "report_url": f"/api/screenings/{s.id}/report.pdf"}
    out["referral"] = services.referral_view(s.referral) if s.referral else None
    out["previous"] = [{"id": o.id, "signed_at": o.signed_at.isoformat(), "worst_grade": max(
        (g for g in (o.final_grade_left, o.final_grade_right) if g is not None), default=None)}
        for o in s.patient.screenings if o.id != s.id and o.status == "signed"]
    return out


# ------------------------------------------------------------------ patients
@router.get("/patients")
def list_patients(q: str = "", db: Session = Depends(get_db)):
    stmt = select(Patient).order_by(Patient.name)
    if q:
        stmt = stmt.where(or_(Patient.name.ilike(f"%{q}%"), Patient.mrn.ilike(f"%{q}%")))
    return [patient_view(p) for p in db.scalars(stmt.limit(50))]


@router.get("/patients/{pid}")
def get_patient(pid: int, db: Session = Depends(get_db)):
    p = db.get(Patient, pid)
    if p is None:
        raise HTTPException(404, "patient not found")
    msgs = db.scalars(select(Message).where(Message.patient_id == pid).order_by(Message.created_at)).all()
    return {**patient_view(p), "screenings": [services.summarize_screening(s) for s in p.screenings],
            "messages": [{"id": m.id, "channel": m.channel, "kind": m.kind, "body": m.body,
                          "created_at": m.created_at.isoformat()} for m in msgs]}


# ------------------------------------------------------------------ capture (technician)
@router.get("/capture/today")
def capture_list(db: Session = Depends(get_db)):
    """Today's screening list: orders from the hospital record system and walk-ins not yet sent to grading."""
    rows = db.scalars(select(Screening).where(Screening.status.in_(["ordered", "captured"]))
                      .order_by(Screening.created_at)).all()
    since = datetime.now() - timedelta(hours=12)
    done = db.scalar(select(func.count()).select_from(Screening).where(Screening.graded_at >= since)) or 0
    return {"pending": [case_view(s) for s in rows], "sent_today": done}


class WalkIn(BaseModel):
    patient_id: int


@router.post("/screenings")
def create_screening(body: WalkIn, db: Session = Depends(get_db), who=Depends(actor)):
    p = db.get(Patient, body.patient_id)
    if p is None:
        raise HTTPException(404, "patient not found")
    s = services.todays_screening(db, p)
    services.audit(db, who[0], who[1], "create_screening", "screening", s.id, "walk-in")
    db.commit()
    return case_view(s)


@router.post("/screenings/{sid}/images")
async def upload_image(sid: int, eye: str = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db),
                       who=Depends(actor)):
    s = get_screening(db, sid)
    if s.status in ("graded", "signed"):
        raise HTTPException(409, "screening already sent for grading")
    data = await file.read()
    if not data:
        raise HTTPException(400, "empty file")
    try:
        img = services.add_image(db, s, eye, data)
    except (ValueError, OSError) as e:
        raise HTTPException(400, f"could not read image: {e}") from e
    services.audit(db, who[0], who[1], "capture", "image", None, f"screening {sid} eye {eye}: {img.quality_label}")
    db.commit()
    return image_view(img)


@router.post("/screenings/{sid}/submit")
def submit(sid: int, db: Session = Depends(get_db), who=Depends(actor)):
    s = get_screening(db, sid)
    if not s.accepted_images():
        raise HTTPException(400, "add at least one photo first")
    services.submit_for_grading(db, s)
    services.audit(db, who[0], who[1], "send_to_grading", "screening", s.id, s.ai_category or "")
    db.commit()
    return case_view(s)


@router.get("/images/{iid}/file")
def image_file(iid: int, db: Session = Depends(get_db)):
    i = db.get(Image, iid)
    if i is None or not Path(i.file_path).exists():
        raise HTTPException(404)
    return FileResponse(i.file_path, media_type="image/jpeg")


@router.get("/images/{iid}/heatmap")
def image_heatmap(iid: int, db: Session = Depends(get_db)):
    i = db.get(Image, iid)
    if i is None or not i.heatmap_path or not Path(i.heatmap_path).exists():
        raise HTTPException(404)
    return FileResponse(i.heatmap_path, media_type="image/jpeg")


# ------------------------------------------------------------------ worklist (doctor)
@router.get("/worklist")
def worklist(db: Session = Depends(get_db)):
    rows = db.scalars(select(Screening).where(Screening.status == "graded")).all()
    tabs: dict[str, list] = {"urgent": [], "review": [], "normal": []}
    for s in rows:
        tab = "urgent" if s.ai_category == "urgent" else ("normal" if s.ai_category == "normal" else "review")
        tabs[tab].append(services.summarize_screening(s))
    for v in tabs.values():
        v.sort(key=lambda r: (-r["ai_priority"], -r["waiting_minutes"]))
    return {"tabs": tabs, "counts": {k: len(v) for k, v in tabs.items()}}


@router.get("/screenings/{sid}")
def get_case(sid: int, db: Session = Depends(get_db)):
    return case_view(get_screening(db, sid))


class SignBody(BaseModel):
    final_grade_left: int | None = None
    final_grade_right: int | None = None
    final_dme: bool | None = None
    final_ungradable: bool | None = None
    referral_urgency: str | None = None
    override_reason: str | None = None
    note: str | None = None
    agree: bool = True  # True = accept the pre-filled AI suggestion as is


@router.post("/screenings/{sid}/sign")
def sign_case(sid: int, body: SignBody, db: Session = Depends(get_db), who=Depends(actor)):
    s = get_screening(db, sid)
    if s.status != "graded":
        raise HTTPException(409, f"screening is {s.status}, not waiting for review")
    final = None
    if not body.agree:
        final = {k: v for k, v in body.model_dump().items()
                 if k.startswith("final_") or k == "referral_urgency"}
        final = {k: v for k, v in final.items() if v is not None or k.startswith("final_grade")}
    try:
        services.sign(db, s, who[0] if who[0] != "Demo user" else "Dr. Rao", final=final,
                      note=body.note, override_reason=body.override_reason)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    db.commit()
    return case_view(s)


class BatchBody(BaseModel):
    screening_ids: list[int]


@router.post("/worklist/batch-sign")
def batch_sign(body: BatchBody, db: Session = Depends(get_db), who=Depends(actor)):
    """Sign several 'confident normal' cases at once, accepting the AI suggestion."""
    signed, skipped = [], []
    for sid in body.screening_ids:
        s = db.get(Screening, sid)
        if s is None or s.status != "graded" or s.ai_category != "normal":
            skipped.append(sid)
            continue
        services.sign(db, s, who[0] if who[0] != "Demo user" else "Dr. Rao", batch=True)
        signed.append(sid)
    db.commit()
    return {"signed": signed, "skipped": skipped}


@router.get("/screenings/{sid}/report.pdf")
def report_pdf(sid: int, db: Session = Depends(get_db)):
    s = get_screening(db, sid)
    path = settings.storage_dir / "reports" / f"screening_{s.id}.pdf"
    if s.status != "signed":
        raise HTTPException(409, "report is available after sign-off")
    if not path.exists():
        from ..reports.pdf import render_report
        render_report(s, path, settings.site_name)
    return FileResponse(path, media_type="application/pdf", filename=f"retinaflow_{s.patient.mrn}_{s.id}.pdf")


@router.get("/grades")
def grades():
    return {"grades": GRADE_NAMES, "urgency": URGENCY_LABEL}


@router.post("/screenings/{sid}/sample-photo")
def sample_photo(sid: int, eye: str, kind: str = "random", db: Session = Depends(get_db), who=Depends(actor)):
    """For demo visitors without fundus photos: take a bundled photo as if the camera had captured it.
    kind = random | good | poor (a technical failure, to show the retake prompt)."""
    import random as _random

    from ..demo.seed import PhotoPool
    s = get_screening(db, sid)
    if s.status in ("graded", "signed"):
        raise HTTPException(409, "screening already sent for grading")
    pool = PhotoPool(_random.Random())
    if kind == "poor":
        src, grade = pool.pick(None), None
    else:
        grade = _random.choices(range(5), weights=[50, 12, 20, 8, 10])[0]
        src = pool.pick(grade)
    img = services.add_image(db, s, eye, src, source="sample", true_grade=grade)
    services.audit(db, who[0], who[1], "capture", "image", img.id, f"sample photo, screening {sid} eye {eye}")
    db.commit()
    return image_view(img)
