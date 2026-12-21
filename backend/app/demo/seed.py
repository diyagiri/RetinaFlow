"""Fill the database with a simulated district-hospital screening program.

  - synthetic patients with type 2 diabetes (names, ages, HbA1c), no real people
  - 8 weeks of signed screenings, referrals in every state, reminders and messages, so the
    tracker and dashboard have history
  - today's clinic: orders waiting for photos (technician) and graded cases waiting for the doctor

Photos come from simulation/demo_images (real DeepDRiD photos, CC BY-SA 4.0, fetched by
simulation/fetch_demo_images.py) or, if that folder is empty, from cartoon drawings.
"""
from __future__ import annotations

import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from ..ai.engine import DemoEngine, get_engine
from ..config import settings
from ..db import SessionLocal, reset_db
from ..models import Image, Patient, Referral, Screening
from .. import services
from ..integration import fhir
from .fundus_synth import synth_fundus

FIRST_F = ["Lakshmi", "Meena", "Kavitha", "Saroja", "Valli", "Anitha", "Revathi", "Shanthi", "Parvathi", "Kamala",
           "Sunita", "Geetha", "Malathi", "Priya", "Fatima", "Mary", "Selvi", "Radha", "Jaya", "Indira"]
FIRST_M = ["Murugan", "Ravi", "Senthil", "Kumar", "Rajesh", "Ganesh", "Subramani", "Arjun", "Mohammed", "Joseph",
           "Pandian", "Velu", "Suresh", "Prakash", "Ramesh", "Karthik", "Balaji", "Anand", "Siva", "Raju"]
FAMILY = ["Krishnan", "Ramasamy", "Natarajan", "Pillai", "Iyer", "Sundaram", "Raman", "Selvam", "Durai", "Rajan",
          "Shanmugam", "Babu", "Khan", "Thomas", "Mani", "Arumugam", "Chandran", "Perumal", "Gopal", "Narayanan"]
VILLAGES = ["Thirumangalam", "Melur", "Usilampatti", "Vadipatti", "Peraiyur", "Madurai East", "Kallikudi", "Sedapatti"]
DOCTOR = "Dr. Rao"
TECH = "Priya (technician)"
COORD = "Anil (coordinator)"

# share of screenings per worse-eye grade in a primary-care diabetic population (prototype assumption)
GRADE_MIX = [0.66, 0.12, 0.13, 0.04, 0.05]


class PhotoPool:
    """Demo photos by grade; analysed once and reused, so seeding stays fast."""

    def __init__(self, rng: random.Random):
        self.rng = rng
        self.by_grade: dict[int, list[Path]] = {g: [] for g in range(5)}
        self.ungradable: list[Path] = []
        self.cache: dict[tuple[str, int | None], dict] = {}
        labels = settings.demo_images_dir / "labels.csv"
        if labels.exists():
            with labels.open() as f:
                for row in csv.DictReader(f):
                    p = settings.demo_images_dir / row["file"]
                    if not p.exists():
                        continue
                    if row.get("quality") == "0" and row.get("grade") in ("", None):
                        self.ungradable.append(p)
                    elif row.get("grade") not in ("", None):
                        self.by_grade[int(float(row["grade"]))].append(p)
        synth_dir = settings.storage_dir / "synthetic_photos"
        for g in range(5):
            if not self.by_grade[g]:
                synth_dir.mkdir(parents=True, exist_ok=True)
                for k in range(3):
                    for eye in ("L", "R"):
                        p = synth_dir / f"synth_g{g}_{eye}_{k}.jpg"
                        if not p.exists():
                            synth_fundus(g, eye, seed=g * 100 + k * 10 + (eye == "L")).save(p, quality=92)
                        self.by_grade[g].append(p)
        if not self.ungradable:
            synth_dir.mkdir(parents=True, exist_ok=True)
            p = synth_dir / "synth_ungradable.jpg"
            if not p.exists():
                synth_fundus(1, "R", seed=999, ungradable=True).save(p, quality=92)
            self.ungradable.append(p)

    @property
    def real_photos(self) -> bool:
        return (settings.demo_images_dir / "labels.csv").exists()

    def pick(self, grade: int | None) -> Path:
        return self.rng.choice(self.ungradable if grade is None else self.by_grade[grade])


def make_patients(db: Session, rng: random.Random, n: int) -> list[Patient]:
    patients = []
    for i in range(n):
        sex = rng.choice(["F", "M"])
        first = rng.choice(FIRST_F if sex == "F" else FIRST_M)
        age = rng.randint(38, 78)
        p = Patient(
            mrn=f"MDU{100200 + i}", name=f"{first} {rng.choice(FAMILY)}", sex=sex,
            birth_date=date.today() - timedelta(days=age * 365 + rng.randint(0, 364)),
            phone=f"+91 9{rng.randint(100000000, 999999999)}", language=rng.choice(["ta", "ta", "ta", "en", "hi"]),
            village=rng.choice(VILLAGES), diabetes_type="T2", diabetes_years=rng.randint(1, max(2, age - 30)),
            hba1c=round(rng.uniform(6.2, 11.5), 1),
            created_at=datetime.now() - timedelta(days=rng.randint(60, 900)))
        db.add(p)
        patients.append(p)
    db.flush()
    return patients


def worse_eye_grade(rng: random.Random, patient: Patient) -> int:
    # longer diabetes and higher HbA1c raise the chance of retinopathy
    risk = min(1.0, 0.4 + patient.diabetes_years / 30 + max(patient.hba1c - 7, 0) / 10)
    w = [GRADE_MIX[0] / risk] + [g * risk for g in GRADE_MIX[1:]]
    return rng.choices(range(5), weights=w)[0]


def add_photos(db: Session, pool: PhotoPool, s: Screening, worse: int, rng: random.Random, at: datetime,
               ungradable_eye: str | None = None, source: str = "seed") -> None:
    other = max(0, worse - rng.choice([0, 0, 1]))
    grades = {"R": worse, "L": other} if rng.random() < 0.5 else {"R": other, "L": worse}
    for eye, g in grades.items():
        if eye == ungradable_eye:
            src, g = pool.pick(None), None
        else:
            src = pool.pick(g)
        key = (str(src), g)
        if key in pool.cache:  # reuse the stored analysis of an identical photo
            cached = pool.cache[key]
            for old in s.images:
                if old.eye == eye:
                    old.accepted = False
            img = Image(screening_id=s.id, eye=eye, file_path=cached["file_path"], heatmap_path=cached["heatmap_path"],
                        source=source, accepted=True, quality_label=cached["ai"]["quality"]["label"],
                        quality_score=cached["ai"]["quality"]["score"], quality_issues=cached["ai"]["quality"]["issues"],
                        ai=cached["ai"], uploaded_at=at)
            db.add(img)
            s.images.append(img)
            s.status = "captured"
            s.captured_at = at
        else:
            img = services.add_image(db, s, eye, src, source=source, true_grade=g, at=at)
            pool.cache[key] = {"file_path": img.file_path, "heatmap_path": img.heatmap_path, "ai": img.ai}


def seed(db: Session, n_patients: int = 90, history_days: int = 56, seed_value: int = 7) -> dict:
    rng = random.Random(seed_value)
    pool = PhotoPool(rng)
    patients = make_patients(db, rng, n_patients)
    now = datetime.now()
    order = list(patients)
    rng.shuffle(order)

    # ---- history: screenings signed over the past weeks
    hist = order[:60]
    for p in hist:
        day = now - timedelta(days=rng.randint(2, history_days), hours=rng.randint(0, 6))
        s = Screening(patient_id=p.id, site=settings.site_name, source="order", status="ordered",
                      created_at=day - timedelta(hours=1))
        db.add(s)
        db.flush()
        worse = worse_eye_grade(rng, p)
        bad_eye = rng.choice(["L", "R"]) if rng.random() < 0.05 else None
        add_photos(db, pool, s, worse, rng, day, ungradable_eye=bad_eye)
        services.submit_for_grading(db, s, at=day + timedelta(minutes=1))
        signed_at = day + timedelta(hours=rng.choice([1, 2, 3, 5, 20]))
        pre = services.prefilled(s)
        final, reason = None, None
        if rng.random() < 0.08 and pre["final_grade_right"] is not None:  # doctor disagrees sometimes
            g = pre["final_grade_right"]
            final = {"final_grade_right": min(4, g + 1) if g < 2 else g - 1}
            reason = rng.choice(["Haemorrhages missed by AI in the inferior arcade",
                                 "Lesions are artefacts (dust on lens)", "Grading borderline; upgraded to be safe"])
        services.sign(db, s, DOCTOR, final=final, override_reason=reason, at=signed_at,
                      batch=s.ai_category == "normal" and rng.random() < 0.7, send_fhir=False)
        services.log_integration(db, "out", "EHR", "FHIR R4", "Transaction Bundle", "logged",
                                 f"Screening #{s.id} for {p.mrn}: DiagnosticReport, Observation, Patient",
                                 {"request": fhir.build_report_bundle(s)}, at=signed_at)
        r = s.referral
        if r is not None:
            age_days = (now - r.created_at).days
            roll = rng.random()
            if age_days > 10 and roll < 0.45:
                r.status, r.booked_for = "seen", (r.created_at + timedelta(days=rng.randint(3, 12))).date()
                r.seen_at = datetime.combine(r.booked_for, datetime.min.time()) + timedelta(hours=10)
            elif roll < 0.7:
                r.status, r.booked_for = "booked", (now + timedelta(days=rng.randint(1, 14))).date()
            if age_days >= settings.reminder_after_days and r.status != "seen":
                services.remind(db, r, at=r.created_at + timedelta(days=settings.reminder_after_days))

    # ---- today: graded cases waiting for Dr. Rao
    for p in order[60:76]:
        t = now - timedelta(minutes=rng.randint(10, 300))
        s = Screening(patient_id=p.id, site=settings.site_name, source="order", status="ordered",
                      created_at=t - timedelta(minutes=30))
        db.add(s)
        db.flush()
        worse = worse_eye_grade(rng, p)
        add_photos(db, pool, s, worse, rng, t, ungradable_eye=rng.choice(["L", "R"]) if rng.random() < 0.07 else None,
                   source="dicom" if rng.random() < 0.5 else "seed")
        services.submit_for_grading(db, s, at=t + timedelta(seconds=40))

    # ---- today: orders from the EHR, waiting for photos
    for p in order[76:88]:
        db.add(Screening(patient_id=p.id, site=settings.site_name, source="order", status="ordered",
                         order_ref=f"sr-{p.mrn.lower()}", created_at=now - timedelta(minutes=rng.randint(5, 240))))
        services.log_integration(db, "in", "EHR", "FHIR R4", "ServiceRequest (screening order)", "ok",
                                 f"Screening order for {p.name} ({p.mrn})", {"resourceType": "ServiceRequest",
                                 "status": "active", "intent": "order", "subject": {"display": p.name}},
                                 at=now - timedelta(minutes=rng.randint(5, 240)))
    services.run_automatic_reminders(db, now)
    db.commit()
    return {"patients": len(patients), "real_photos": pool.real_photos, "engine": get_engine().mode}


def reset_and_seed() -> dict:
    reset_db()
    with SessionLocal() as db:
        return seed(db)


if __name__ == "__main__":
    print(reset_and_seed())
