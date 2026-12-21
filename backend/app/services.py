"""Workflow logic shared by the API routes, the seed script and the integration pollers."""
from __future__ import annotations

import shutil
import uuid
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .ai.engine import (GRADE_NAMES, URGENCY_LABEL, DemoEngine, get_engine, patient_category,
                        referral_urgency)
from .config import settings
from .integration import fhir
from .integration.dicom import read_fundus_dicom
from .models import AuditEvent, Image, IntegrationEvent, Message, Patient, Referral, Screening
from .reports.pdf import render_report


# ------------------------------------------------------------------ logging helpers
def audit(db: Session, actor: str, role: str, action: str, entity: str, entity_id: int | None, detail: str = "",
          at: datetime | None = None) -> None:
    db.add(AuditEvent(actor=actor, role=role, action=action, entity=entity, entity_id=entity_id, detail=detail,
                      at=at or datetime.now()))


def log_integration(db: Session, direction: str, system: str, standard: str, kind: str, status: str, summary: str,
                    payload: dict | None = None, at: datetime | None = None) -> IntegrationEvent:
    ev = IntegrationEvent(direction=direction, system=system, standard=standard, kind=kind, status=status,
                          summary=summary, payload=payload or {}, at=at or datetime.now())
    db.add(ev)
    return ev


def send_message(db: Session, patient: Patient, kind: str, body: str, at: datetime | None = None,
                 channel: str = "sms") -> Message:
    msg = Message(patient_id=patient.id, channel=channel, to=patient.phone, kind=kind, body=body,
                  created_at=at or datetime.now())
    db.add(msg)
    return msg


# ------------------------------------------------------------------ capture
def image_dir() -> Path:
    d = settings.storage_dir / "images"
    d.mkdir(parents=True, exist_ok=True)
    return d


def add_image(db: Session, s: Screening, eye: str, src: Path | bytes, source: str = "upload",
              true_grade: int | None = None, dicom_uid: str | None = None, at: datetime | None = None) -> Image:
    """Store a photo for one eye, run the quality check and the AI, and replace any earlier photo of that eye."""
    eye = eye.upper()
    if eye not in ("L", "R"):
        raise ValueError("eye must be L or R")
    stem = f"s{s.id}_{eye}_{uuid.uuid4().hex[:8]}"
    dest = image_dir() / f"{stem}.jpg"
    if isinstance(src, bytes):
        dest.write_bytes(src)
    else:
        shutil.copyfile(src, dest)
    # normalise to an RGB JPEG so every later step can rely on it
    from PIL import Image as PILImage
    with PILImage.open(dest) as im:
        im.convert("RGB").save(dest, quality=92)

    engine = get_engine()
    heat = image_dir() / f"{stem}_heat.jpg"
    if isinstance(engine, DemoEngine):
        ai = engine.analyze(dest, heat, true_grade=true_grade)
    else:
        ai = engine.analyze(dest, heat)
    for old in s.images:
        if old.eye == eye and old.accepted:
            old.accepted = False
    img = Image(screening_id=s.id, eye=eye, file_path=str(dest), heatmap_path=str(heat), source=source,
                dicom_sop_uid=dicom_uid, accepted=True, quality_label=ai["quality"]["label"],
                quality_score=ai["quality"]["score"], quality_issues=ai["quality"]["issues"], ai=ai,
                uploaded_at=at or datetime.now())
    db.add(img)
    s.images.append(img)
    if s.status == "ordered":
        s.status = "captured"
    s.captured_at = at or datetime.now()
    return img


def submit_for_grading(db: Session, s: Screening, at: datetime | None = None) -> Screening:
    results = [i.ai for i in s.accepted_images()]
    cat, priority, grade, referable = patient_category(results)
    s.ai_category, s.ai_priority, s.ai_grade, s.ai_referable = cat, priority, grade, referable
    s.status = "graded"
    s.graded_at = at or datetime.now()
    return s


def prefilled(s: Screening) -> dict:
    """The report the doctor sees, pre-filled from the AI."""
    by_eye = {i.eye: i.ai for i in s.accepted_images()}

    def eye_grade(e):
        r = by_eye.get(e)
        return r["grade"] if r and r["quality"]["gradable"] else None
    left, right = eye_grade("L"), eye_grade("R")
    gradable = [g for g in (left, right) if g is not None]
    ungradable = not gradable
    dme = any(r.get("dme_risk", 0) >= 1 for r in by_eye.values() if r["quality"]["gradable"])
    worst = max(gradable) if gradable else None
    return {"final_grade_left": left, "final_grade_right": right, "final_dme": dme,
            "final_ungradable": ungradable,
            "referral_urgency": referral_urgency(worst, dme, ungradable)}


# ------------------------------------------------------------------ sign-off
def sign(db: Session, s: Screening, signer: str, final: dict | None = None, note: str | None = None,
         override_reason: str | None = None, batch: bool = False, at: datetime | None = None,
         send_fhir: bool = True) -> Screening:
    pre = prefilled(s)
    explicit_urgency = (final or {}).get("referral_urgency")
    final = {**pre, **(final or {}), "referral_urgency": explicit_urgency}
    if not final.get("final_ungradable") and final.get("final_grade_left") is None and final.get("final_grade_right") is None:
        final["final_ungradable"] = True
    worst = max((g for g in (final["final_grade_left"], final["final_grade_right"]) if g is not None), default=None)
    final["referral_urgency"] = (final.get("referral_urgency")
                                 or referral_urgency(worst, bool(final["final_dme"]), bool(final["final_ungradable"])))
    agreed = all(final[k] == pre[k] for k in ("final_grade_left", "final_grade_right", "final_dme", "final_ungradable"))
    if not agreed and not override_reason:
        raise ValueError("A reason is required when changing the AI suggestion")
    for k, v in final.items():
        setattr(s, k, v)
    s.agreed_with_ai = agreed
    s.override_reason = override_reason
    s.doctor_note = note
    s.signed_by = signer
    s.signed_at = at or datetime.now()
    s.status = "signed"
    s.batch_signed = batch
    db.flush()

    pdf = render_report(s, settings.storage_dir / "reports" / f"screening_{s.id}.pdf", settings.site_name)
    p = s.patient
    urgency = s.referral_urgency
    needs_referral = urgency in ("urgent", "1_month", "6_months")
    if needs_referral and s.referral is None:
        reason = fhir.conclusion_text(s)
        ref = Referral(screening_id=s.id, patient=p, urgency=urgency, reason=reason[:200], created_at=s.signed_at,
                       status="referred", reminders_sent=0, coordinator_alerted=False)
        db.add(ref)
        s.referral = ref
        db.flush()
    body = (f"RetinaFlow: Dear {p.name.split()[0]}, your diabetic eye screening result is ready. "
            f"{'Please visit the eye clinic: ' + URGENCY_LABEL[urgency] + '.' if needs_referral else 'No treatment needed now. Next screening in 12 months.'}"
            f" Questions? Call the screening desk.")
    send_message(db, p, "result", body, at=s.signed_at)
    audit(db, signer, "doctor", "batch_sign" if batch else "sign", "screening", s.id,
          f"{'agreed with AI' if agreed else 'changed AI suggestion: ' + (override_reason or '')}", at=s.signed_at)
    if send_fhir:
        push_report(db, s, pdf, at=s.signed_at)
    return s


def push_report(db: Session, s: Screening, pdf: Path | None = None, at: datetime | None = None) -> IntegrationEvent:
    bundle = fhir.build_report_bundle(s, pdf)
    status, summary, response = fhir.send_bundle(bundle)
    shown = {**bundle, "entry": [
        {**e, "resource": {**e["resource"], "presentedForm": [{"contentType": "application/pdf", "title": "Screening report",
                                                               "data": "<base64 PDF omitted>"}]}}
        if e["resource"]["resourceType"] == "DiagnosticReport" and "presentedForm" in e["resource"] else e
        for e in bundle["entry"]]}
    kinds = sorted({e["resource"]["resourceType"] for e in bundle["entry"]})
    return log_integration(db, "out", "EHR", "FHIR R4", "Transaction Bundle", status,
                           f"Screening #{s.id} for {s.patient.mrn}: {', '.join(kinds)}. {summary}",
                           {"request": shown, "response": response}, at=at)


# ------------------------------------------------------------------ referrals
def referral_view(r: Referral, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    days = (now - r.created_at).days
    overdue = r.status == "referred" and days >= settings.overdue_after_days
    column = "seen" if r.status == "seen" else ("booked" if r.status == "booked" else ("overdue" if overdue else "referred"))
    return {"id": r.id, "screening_id": r.screening_id, "patient_id": r.patient_id, "patient_name": r.patient.name,
            "mrn": r.patient.mrn, "phone": r.patient.phone, "urgency": r.urgency, "urgency_label": URGENCY_LABEL[r.urgency],
            "reason": r.reason, "status": r.status, "column": column, "created_at": r.created_at.isoformat(),
            "days_since_referral": days, "booked_for": r.booked_for.isoformat() if r.booked_for else None,
            "seen_at": r.seen_at.isoformat() if r.seen_at else None, "reminders_sent": r.reminders_sent,
            "last_reminder_at": r.last_reminder_at.isoformat() if r.last_reminder_at else None,
            "coordinator_alerted": r.coordinator_alerted}


def remind(db: Session, r: Referral, actor: str = "system", at: datetime | None = None) -> Message:
    at = at or datetime.now()
    p = r.patient
    msg = send_message(db, p, "reminder",
                       f"RetinaFlow reminder: {p.name.split()[0]}, your eye check found changes that need the eye clinic "
                       f"({URGENCY_LABEL[r.urgency].lower()}). Reply 1 to book a visit or call the screening desk.",
                       at=at, channel="whatsapp" if r.reminders_sent else "sms")
    r.reminders_sent += 1
    r.last_reminder_at = at
    audit(db, actor, "coordinator" if actor != "system" else "system", "reminder", "referral", r.id, at=at)
    return msg


def run_automatic_reminders(db: Session, now: datetime | None = None) -> dict:
    """Spec rule: reminder 7 days after referral if not booked; alert the coordinator after 14."""
    now = now or datetime.now()
    sent = alerted = 0
    for r in db.scalars(select(Referral).where(Referral.status == "referred")):
        days = (now - r.created_at).days
        if days >= settings.reminder_after_days and r.reminders_sent == 0:
            remind(db, r, at=now)
            sent += 1
        if days >= settings.overdue_after_days and not r.coordinator_alerted:
            r.coordinator_alerted = True
            audit(db, "system", "system", "overdue_alert", "referral", r.id, f"{days} days without a booking", at=now)
            alerted += 1
    return {"reminders_sent": sent, "coordinator_alerts": alerted}


# ------------------------------------------------------------------ DICOM in
def todays_screening(db: Session, patient: Patient) -> Screening:
    s = db.scalar(select(Screening).where(Screening.patient_id == patient.id,
                                          Screening.status.in_(["ordered", "captured"])))
    if s is None:
        s = Screening(patient_id=patient.id, site=settings.site_name, source="walk-in", status="ordered")
        db.add(s)
        db.flush()
    return s


def ingest_dicom(db: Session, data: bytes, via: str = "STOW") -> Image:
    d = read_fundus_dicom(data)
    patient = db.scalar(select(Patient).where(Patient.mrn == d.patient_id))
    if patient is None:
        log_integration(db, "in", "PACS", "DICOM", "Ophthalmic Photography", "error",
                        f"Unknown patient {d.patient_id}; image held for manual matching",
                        {"PatientID": d.patient_id, "SOPInstanceUID": d.sop_instance_uid})
        raise LookupError(f"no patient with MRN {d.patient_id}")
    s = todays_screening(db, patient)
    tmp = image_dir() / f"dicom_{uuid.uuid4().hex[:8]}.jpg"
    d.image.save(tmp, quality=95)
    img = add_image(db, s, d.laterality, tmp, source="dicom", dicom_uid=d.sop_instance_uid)
    tmp.unlink(missing_ok=True)
    log_integration(db, "in", "PACS", "DICOM", "Ophthalmic Photography", "ok",
                    f"{d.laterality} eye for {patient.name} ({patient.mrn}) via {via}; quality: {img.quality_label}",
                    {"PatientID": d.patient_id, "PatientName": d.patient_name, "ImageLaterality": d.laterality,
                     "SOPClassUID": "1.2.840.10008.5.1.4.1.1.77.1.5.1 (Ophthalmic Photography 8 Bit)",
                     "SOPInstanceUID": d.sop_instance_uid, "StudyInstanceUID": d.study_instance_uid,
                     "Rows": d.image.height, "Columns": d.image.width})
    return img


def summarize_screening(s: Screening, now: datetime | None = None) -> dict:
    now = now or datetime.now()
    p = s.patient
    eyes = {}
    for i in s.accepted_images():
        eyes[i.eye] = {"image_id": i.id, "grade": i.ai.get("grade"), "grade_name": i.ai.get("grade_name"),
                       "p_referable": i.ai.get("p_referable"), "confidence": i.ai.get("confidence"),
                       "category": i.ai.get("category"), "quality": i.quality_label,
                       "gradable": i.ai.get("quality", {}).get("gradable", True)}
    since = s.graded_at or s.created_at
    return {"id": s.id, "status": s.status, "patient": {"id": p.id, "name": p.name, "mrn": p.mrn, "age": p.age,
                                                         "sex": p.sex, "diabetes_years": p.diabetes_years,
                                                         "hba1c": p.hba1c},
            "ai_category": s.ai_category, "ai_priority": s.ai_priority, "ai_grade": s.ai_grade,
            "ai_grade_name": GRADE_NAMES[s.ai_grade] if s.ai_grade is not None else None,
            "eyes": eyes, "waiting_minutes": int((now - since).total_seconds() // 60),
            "created_at": s.created_at.isoformat(), "captured_at": s.captured_at.isoformat() if s.captured_at else None,
            "graded_at": s.graded_at.isoformat() if s.graded_at else None,
            "signed_at": s.signed_at.isoformat() if s.signed_at else None, "source": s.source}
