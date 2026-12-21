"""Referral tracker, program dashboard, messages (mock phone), audit log."""
from __future__ import annotations

import csv
import io
import statistics
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import services
from ..ai.engine import GRADE_NAMES
from ..db import get_db
from ..models import AuditEvent, Image, Message, Referral, Screening
from .workflow import actor

router = APIRouter(prefix="/api", tags=["program"])

# Assumptions for the time-saved estimate, shown in the UI next to the number
MINUTES_PER_FULL_READ = 2.0     # typical reported grading time for a two-field screening
MINUTES_PER_BATCH_READ = 0.25   # glance-and-confirm for AI "confident normal" cases


# ------------------------------------------------------------------ referrals
@router.get("/referrals")
def referrals(db: Session = Depends(get_db)):
    now = datetime.now()
    rows = [services.referral_view(r, now) for r in db.scalars(select(Referral).order_by(Referral.created_at.desc()))]
    columns = {c: [r for r in rows if r["column"] == c] for c in ("referred", "booked", "seen", "overdue")}
    return {"columns": columns, "counts": {k: len(v) for k, v in columns.items()}}


class ReferralUpdate(BaseModel):
    status: str  # referred | booked | seen
    booked_for: date | None = None


@router.patch("/referrals/{rid}")
def update_referral(rid: int, body: ReferralUpdate, db: Session = Depends(get_db), who=Depends(actor)):
    r = db.get(Referral, rid)
    if r is None:
        raise HTTPException(404, "referral not found")
    if body.status not in ("referred", "booked", "seen"):
        raise HTTPException(422, "status must be referred, booked or seen")
    r.status = body.status
    if body.status == "booked":
        r.booked_for = body.booked_for or (date.today() + timedelta(days=7))
    if body.status == "seen":
        r.seen_at = datetime.now()
    services.audit(db, who[0], who[1], f"referral_{body.status}", "referral", r.id)
    db.commit()
    return services.referral_view(r)


@router.post("/referrals/{rid}/remind")
def remind(rid: int, db: Session = Depends(get_db), who=Depends(actor)):
    r = db.get(Referral, rid)
    if r is None:
        raise HTTPException(404, "referral not found")
    msg = services.remind(db, r, actor=who[0])
    db.commit()
    return {"referral": services.referral_view(r), "message": {"channel": msg.channel, "to": msg.to, "body": msg.body}}


@router.post("/referrals/run-reminders")
def run_reminders(db: Session = Depends(get_db)):
    res = services.run_automatic_reminders(db)
    db.commit()
    return res


@router.get("/referrals/export.csv")
def export_referrals(db: Session = Depends(get_db)):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["patient", "mrn", "phone", "urgency", "status", "days_since_referral", "booked_for", "reminders_sent", "reason"])
    for r in db.scalars(select(Referral).order_by(Referral.created_at)):
        v = services.referral_view(r)
        w.writerow([v["patient_name"], v["mrn"], v["phone"], v["urgency_label"], v["column"], v["days_since_referral"],
                    v["booked_for"] or "", v["reminders_sent"], v["reason"]])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": "attachment; filename=referrals.csv"})


# ------------------------------------------------------------------ dashboard
def _median(xs):
    return round(statistics.median(xs), 1) if xs else None


@router.get("/dashboard")
def dashboard(days: int = 60, db: Session = Depends(get_db)):
    now = datetime.now()
    since = now - timedelta(days=days)
    screened = db.scalars(select(Screening).where(Screening.graded_at >= since)).all()
    signed = [s for s in screened if s.status == "signed"]
    refs = db.scalars(select(Referral).where(Referral.created_at >= since)).all()
    views = [services.referral_view(r, now) for r in refs]
    images = db.scalars(select(Image).join(Screening).where(Screening.graded_at >= since)).all()

    retakes = sum(1 for i in images if not i.accepted)
    flagged = sum(1 for i in images if i.quality_label != "Good")
    # technical failure: at least one eye's accepted photo could not be graded
    tech_fail = sum(1 for s in signed if any(not i.ai.get("quality", {}).get("gradable", True)
                                             for i in s.accepted_images()))
    hours = [(s.signed_at - s.captured_at).total_seconds() / 3600 for s in signed if s.captured_at]
    urgent_hours = [(s.signed_at - s.captured_at).total_seconds() / 3600 for s in signed
                    if s.captured_at and s.ai_category == "urgent"]
    agreed = [s.agreed_with_ai for s in signed if s.agreed_with_ai is not None]
    batch = sum(1 for s in signed if s.batch_signed)
    minutes_today_style = len(signed) * MINUTES_PER_FULL_READ
    minutes_with_ai = (len(signed) - batch) * MINUTES_PER_FULL_READ + batch * MINUTES_PER_BATCH_READ

    weekly: dict[str, dict] = {}
    for s in screened:
        wk = (s.graded_at - timedelta(days=s.graded_at.weekday())).strftime("%d %b")
        row = weekly.setdefault(wk, {"week": wk, "screened": 0, "referable": 0, "_d": s.graded_at.date()})
        row["screened"] += 1
        row["referable"] += int(bool(s.referral))
    weekly_rows = sorted(weekly.values(), key=lambda r: r["_d"])
    for r in weekly_rows:
        r.pop("_d")

    grade_counts = [0] * 5
    for s in signed:
        g = max((x for x in (s.final_grade_left, s.final_grade_right) if x is not None), default=None)
        if g is not None:
            grade_counts[g] += 1

    eligible = [v for v in views if v["days_since_referral"] >= 30]  # old enough to judge follow-up
    return {
        "window_days": days,
        "screened": len(screened),
        "signed": len(signed),
        "awaiting_review": sum(1 for s in screened if s.status == "graded"),
        "technical_failure_rate": round(tech_fail / len(signed), 3) if signed else 0,
        "photos_flagged_at_capture": flagged,
        "retakes_taken": retakes,
        "referable": len(refs),
        "funnel": [
            {"stage": "Screened", "count": len(signed)},
            {"stage": "Referable", "count": len(refs)},
            {"stage": "Appointment booked", "count": sum(1 for v in views if v["status"] in ("booked", "seen"))},
            {"stage": "Seen at eye clinic", "count": sum(1 for v in views if v["status"] == "seen")},
        ],
        "overdue": sum(1 for v in views if v["column"] == "overdue"),
        "follow_up_rate": round(sum(1 for v in views if v["status"] == "seen") / len(views), 3) if views else None,
        "follow_up_rate_30d": round(sum(1 for v in eligible if v["status"] == "seen") / len(eligible), 3) if eligible else None,
        "median_hours_to_result": _median(hours),
        "median_hours_to_result_urgent": _median(urgent_hours),
        "doctor_ai_agreement": round(sum(agreed) / len(agreed), 3) if agreed else None,
        "batch_signed_share": round(batch / len(signed), 3) if signed else 0,
        "reading_hours_saved": round((minutes_today_style - minutes_with_ai) / 60, 1),
        "assumptions": {"minutes_per_full_read": MINUTES_PER_FULL_READ, "minutes_per_batch_read": MINUTES_PER_BATCH_READ},
        "weekly": weekly_rows,
        "grade_distribution": [{"grade": GRADE_NAMES[i], "count": c} for i, c in enumerate(grade_counts)],
    }


# ------------------------------------------------------------------ messages and audit
@router.get("/messages")
def messages(patient_id: int | None = None, limit: int = 30, db: Session = Depends(get_db)):
    stmt = select(Message).order_by(Message.created_at.desc()).limit(limit)
    if patient_id:
        stmt = stmt.where(Message.patient_id == patient_id)
    return [{"id": m.id, "patient_id": m.patient_id, "to": m.to, "channel": m.channel, "kind": m.kind, "body": m.body,
             "created_at": m.created_at.isoformat()} for m in db.scalars(stmt)]


@router.get("/audit")
def audit_log(limit: int = 100, db: Session = Depends(get_db)):
    return [{"at": a.at.isoformat(), "actor": a.actor, "role": a.role, "action": a.action, "entity": a.entity,
             "entity_id": a.entity_id, "detail": a.detail}
            for a in db.scalars(select(AuditEvent).order_by(AuditEvent.at.desc()).limit(limit))]
