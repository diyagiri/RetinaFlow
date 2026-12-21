"""Database tables. One screening = one patient visit with up to one accepted photo per eye."""
from __future__ import annotations

from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def now() -> datetime:
    return datetime.now()


class Patient(Base):
    __tablename__ = "patients"
    id: Mapped[int] = mapped_column(primary_key=True)
    mrn: Mapped[str] = mapped_column(String(32), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120))
    sex: Mapped[str] = mapped_column(String(8))
    birth_date: Mapped[date] = mapped_column(Date)
    phone: Mapped[str] = mapped_column(String(20))
    language: Mapped[str] = mapped_column(String(16), default="en")
    village: Mapped[str] = mapped_column(String(80), default="")
    diabetes_type: Mapped[str] = mapped_column(String(8), default="T2")
    diabetes_years: Mapped[int] = mapped_column(Integer, default=0)
    hba1c: Mapped[float | None] = mapped_column(Float, nullable=True)
    fhir_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)

    screenings: Mapped[list[Screening]] = relationship(back_populates="patient", order_by="Screening.created_at")

    @property
    def age(self) -> int:
        today = date.today()
        b = self.birth_date
        return today.year - b.year - ((today.month, today.day) < (b.month, b.day))


class Screening(Base):
    __tablename__ = "screenings"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    site: Mapped[str] = mapped_column(String(120), default="")
    source: Mapped[str] = mapped_column(String(16), default="order")  # order (from EHR) | walk-in
    order_ref: Mapped[str | None] = mapped_column(String(64), nullable=True)  # FHIR ServiceRequest id
    # ordered -> captured -> graded (AI done, waiting for doctor) -> signed
    status: Mapped[str] = mapped_column(String(16), default="ordered", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    captured_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    graded_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    signed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # AI triage (worst eye)
    ai_category: Mapped[str | None] = mapped_column(String(16), nullable=True)  # urgent | review | normal | ungradable
    ai_priority: Mapped[float] = mapped_column(Float, default=0.0)
    ai_grade: Mapped[int | None] = mapped_column(Integer, nullable=True)
    ai_referable: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    # doctor sign-off
    signed_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    final_grade_left: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_grade_right: Mapped[int | None] = mapped_column(Integer, nullable=True)
    final_dme: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    final_ungradable: Mapped[bool] = mapped_column(Boolean, default=False)
    referral_urgency: Mapped[str | None] = mapped_column(String(16), nullable=True)  # urgent|1_month|6_months|12_months
    agreed_with_ai: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    doctor_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    batch_signed: Mapped[bool] = mapped_column(Boolean, default=False)

    patient: Mapped[Patient] = relationship(back_populates="screenings")
    images: Mapped[list[Image]] = relationship(back_populates="screening", cascade="all, delete-orphan",
                                               order_by="Image.uploaded_at")
    referral: Mapped[Referral | None] = relationship(back_populates="screening", uselist=False)

    def accepted_images(self) -> list[Image]:
        return [i for i in self.images if i.accepted]


class Image(Base):
    __tablename__ = "images"
    id: Mapped[int] = mapped_column(primary_key=True)
    screening_id: Mapped[int] = mapped_column(ForeignKey("screenings.id"), index=True)
    eye: Mapped[str] = mapped_column(String(1))  # L | R
    file_path: Mapped[str] = mapped_column(String(255))
    heatmap_path: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source: Mapped[str] = mapped_column(String(16), default="upload")  # upload | dicom | seed
    dicom_sop_uid: Mapped[str | None] = mapped_column(String(128), nullable=True)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    accepted: Mapped[bool] = mapped_column(Boolean, default=True)
    quality_label: Mapped[str] = mapped_column(String(32), default="Good")
    quality_score: Mapped[float] = mapped_column(Float, default=1.0)
    quality_issues: Mapped[list] = mapped_column(JSON, default=list)
    ai: Mapped[dict] = mapped_column(JSON, default=dict)

    screening: Mapped[Screening] = relationship(back_populates="images")


class Referral(Base):
    __tablename__ = "referrals"
    id: Mapped[int] = mapped_column(primary_key=True)
    screening_id: Mapped[int] = mapped_column(ForeignKey("screenings.id"), unique=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    urgency: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(String(200), default="")
    status: Mapped[str] = mapped_column(String(16), default="referred")  # referred | booked | seen
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)
    booked_for: Mapped[date | None] = mapped_column(Date, nullable=True)
    seen_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    reminders_sent: Mapped[int] = mapped_column(Integer, default=0)
    last_reminder_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    coordinator_alerted: Mapped[bool] = mapped_column(Boolean, default=False)
    fhir_id: Mapped[str | None] = mapped_column(String(64), nullable=True)

    screening: Mapped[Screening] = relationship(back_populates="referral")
    patient: Mapped[Patient] = relationship()


class Message(Base):
    """Outbox for SMS / WhatsApp. Nothing is really sent; the mock phone panel shows these."""
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(ForeignKey("patients.id"), index=True)
    channel: Mapped[str] = mapped_column(String(12), default="sms")
    to: Mapped[str] = mapped_column(String(20))
    kind: Mapped[str] = mapped_column(String(24))  # result | reminder | recall
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=now)


class AuditEvent(Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    actor: Mapped[str] = mapped_column(String(80))
    role: Mapped[str] = mapped_column(String(24))
    action: Mapped[str] = mapped_column(String(40))
    entity: Mapped[str] = mapped_column(String(24))
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[str] = mapped_column(Text, default="")


class IntegrationEvent(Base):
    """Log of every message exchanged with the (simulated) hospital systems."""
    __tablename__ = "integration_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=now, index=True)
    direction: Mapped[str] = mapped_column(String(4))  # in | out
    system: Mapped[str] = mapped_column(String(16))  # PACS | EHR
    standard: Mapped[str] = mapped_column(String(24))  # DICOM | FHIR R4
    kind: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(16))  # ok | logged | error
    summary: Mapped[str] = mapped_column(String(255))
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
