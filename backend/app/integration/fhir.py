"""FHIR R4 out (and orders in).

A signed screening becomes a transaction Bundle:
  Patient (conditional update on the hospital MRN, so no duplicates)
  Observation x per eye: DR grade (ICDR 0-4), plus referable DR and macular edema
  DiagnosticReport: the signed result, with the PDF attached and a plain-language conclusion
  ServiceRequest: the referral to the eye clinic, when one is needed

Codes: eye laterality uses SNOMED CT body-site codes. DR grade and the report use a local RetinaFlow
code system; a real deployment would map these to the codes in the HL7 FHIR ophthalmology guide.

If FHIR_BASE_URL points at a server (HAPI FHIR in docker compose), the Bundle is POSTed there.
Otherwise it is only logged in the integration console, which is enough to show the message.
"""
from __future__ import annotations

import base64
import uuid
from datetime import datetime, timedelta
from pathlib import Path

import httpx

from ..ai.engine import GRADE_NAMES, URGENCY_DAYS, URGENCY_LABEL
from ..config import settings
from ..models import Patient, Screening

MRN_SYSTEM = "urn:retinaflow:hospital-mrn"
LOCAL = "https://github.com/diyagiri/RetinaFlow/fhir/CodeSystem"
SNOMED = "http://snomed.info/sct"
EYE_SITE = {"R": ("362503005", "Entire right eye"), "L": ("362502000", "Entire left eye")}
SCREENING_CODE = {"system": f"{LOCAL}/procedure", "code": "dr-screening",
                  "display": "Diabetic retinopathy screening (fundus photography)"}


def patient_resource(p: Patient) -> dict:
    given, _, family = p.name.rpartition(" ")
    return {
        "resourceType": "Patient",
        "identifier": [{"system": MRN_SYSTEM, "value": p.mrn}],
        "name": [{"text": p.name, "family": family or p.name, "given": [given] if given else []}],
        "gender": {"F": "female", "M": "male"}.get(p.sex, "unknown"),
        "birthDate": p.birth_date.isoformat(),
        "telecom": [{"system": "phone", "value": p.phone, "use": "mobile"}],
        "communication": [{"language": {"coding": [{"system": "urn:ietf:bcp:47", "code": p.language}]},
                           "preferred": True}],
    }


def _grade_obs(s: Screening, eye: str, grade: int, patient_ref: str) -> dict:
    code, display = EYE_SITE[eye]
    return {
        "resourceType": "Observation",
        "status": "final",
        "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/observation-category",
                                  "code": "exam", "display": "Exam"}]}],
        "code": {"coding": [{"system": f"{LOCAL}/observation", "code": "icdr-grade",
                             "display": "Diabetic retinopathy severity (ICDR scale)"}],
                 "text": "Diabetic retinopathy grade"},
        "subject": {"reference": patient_ref},
        "effectiveDateTime": (s.captured_at or s.created_at).isoformat(),
        "bodySite": {"coding": [{"system": SNOMED, "code": code, "display": display}]},
        "valueCodeableConcept": {"coding": [{"system": f"{LOCAL}/icdr", "code": str(grade),
                                             "display": GRADE_NAMES[grade]}], "text": GRADE_NAMES[grade]},
        "method": {"text": "AI-assisted grading, confirmed by ophthalmologist"},
        "performer": [{"display": s.signed_by or "Ophthalmologist"}],
    }


def _bool_obs(s: Screening, code: str, display: str, value: bool, patient_ref: str) -> dict:
    return {
        "resourceType": "Observation",
        "status": "final",
        "code": {"coding": [{"system": f"{LOCAL}/observation", "code": code, "display": display}], "text": display},
        "subject": {"reference": patient_ref},
        "effectiveDateTime": (s.captured_at or s.created_at).isoformat(),
        "valueBoolean": bool(value),
    }


def conclusion_text(s: Screening) -> str:
    if s.final_ungradable:
        return "Photos could not be graded. An eye examination is needed."
    worst = max(g for g in (s.final_grade_left, s.final_grade_right) if g is not None)
    text = f"{GRADE_NAMES[worst]} (worse eye)"
    if s.final_dme:
        text += " with signs of macular edema"
    return text + f". Follow-up: {URGENCY_LABEL[s.referral_urgency or '12_months']}."


def build_report_bundle(s: Screening, pdf_path: Path | None = None) -> dict:
    p = s.patient
    pat_uuid = f"urn:uuid:{uuid.uuid4()}"
    entries: list[dict] = [{
        "fullUrl": pat_uuid, "resource": patient_resource(p),
        "request": {"method": "PUT", "url": f"Patient?identifier={MRN_SYSTEM}|{p.mrn}"},
    }]
    obs_refs = []
    grades = {"R": s.final_grade_right, "L": s.final_grade_left}
    for eye, grade in grades.items():
        if grade is None:
            continue
        u = f"urn:uuid:{uuid.uuid4()}"
        entries.append({"fullUrl": u, "resource": _grade_obs(s, eye, grade, pat_uuid),
                        "request": {"method": "POST", "url": "Observation"}})
        obs_refs.append({"reference": u})
    worst = max((g for g in grades.values() if g is not None), default=0)
    referable = (worst >= 2 or bool(s.final_dme)) and not s.final_ungradable
    for code, display, value in [("referable-dr", "Referable diabetic retinopathy", referable),
                                 ("dme-present", "Diabetic macular edema suspected", bool(s.final_dme))]:
        u = f"urn:uuid:{uuid.uuid4()}"
        entries.append({"fullUrl": u, "resource": _bool_obs(s, code, display, value, pat_uuid),
                        "request": {"method": "POST", "url": "Observation"}})
        obs_refs.append({"reference": u})

    report = {
        "resourceType": "DiagnosticReport",
        "status": "final",
        "category": [{"coding": [{"system": "http://terminology.hl7.org/CodeSystem/v2-0074", "code": "OPH",
                                  "display": "Ophthalmology"}]}],
        "code": {"coding": [SCREENING_CODE], "text": "Diabetic retinopathy screening report"},
        "subject": {"reference": pat_uuid},
        "effectiveDateTime": (s.captured_at or s.created_at).isoformat(),
        "issued": (s.signed_at or datetime.now()).astimezone().isoformat(),
        "performer": [{"display": s.signed_by or "Ophthalmologist"}],
        "result": obs_refs,
        "conclusion": conclusion_text(s),
        "identifier": [{"system": "urn:retinaflow:screening", "value": str(s.id)}],
    }
    if s.order_ref:
        report["basedOn"] = [{"reference": f"ServiceRequest/{s.order_ref}"}]
    if pdf_path and pdf_path.exists():
        report["presentedForm"] = [{"contentType": "application/pdf", "title": "Screening report",
                                    "data": base64.b64encode(pdf_path.read_bytes()).decode()}]
    entries.append({"fullUrl": f"urn:uuid:{uuid.uuid4()}", "resource": report,
                    "request": {"method": "POST", "url": "DiagnosticReport"}})

    if s.referral_urgency in ("urgent", "1_month", "6_months") or s.final_ungradable:
        start = s.signed_at or datetime.now()
        entries.append({"fullUrl": f"urn:uuid:{uuid.uuid4()}", "resource": {
            "resourceType": "ServiceRequest",
            "status": "active",
            "intent": "order",
            "priority": "urgent" if s.referral_urgency == "urgent" else "routine",
            "code": {"text": "Referral to eye clinic (retina)"},
            "subject": {"reference": pat_uuid},
            "authoredOn": start.astimezone().isoformat(),
            "occurrencePeriod": {"start": start.date().isoformat(),
                                 "end": (start + timedelta(days=URGENCY_DAYS[s.referral_urgency or "1_month"])).date().isoformat()},
            "reasonCode": [{"text": conclusion_text(s)}],
            "requester": {"display": s.signed_by or "Ophthalmologist"},
        }, "request": {"method": "POST", "url": "ServiceRequest"}})
    return {"resourceType": "Bundle", "type": "transaction", "entry": entries}


def send_bundle(bundle: dict) -> tuple[str, str, dict]:
    """POST to the FHIR server if configured. Returns (status, summary, response)."""
    if not settings.fhir_base_url:
        return "logged", "No FHIR server configured; message logged only", {}
    try:
        r = httpx.post(settings.fhir_base_url.rstrip("/"), json=bundle, timeout=20,
                       headers={"Content-Type": "application/fhir+json"})
        body = r.json() if r.headers.get("content-type", "").startswith("application/fhir+json") or \
            r.headers.get("content-type", "").startswith("application/json") else {"text": r.text[:500]}
        if r.status_code < 300:
            created = [e.get("response", {}).get("location", "") for e in body.get("entry", [])]
            return "ok", f"Accepted by FHIR server ({r.status_code}); {len(created)} resources", body
        return "error", f"FHIR server returned {r.status_code}", body
    except httpx.HTTPError as e:
        return "error", f"FHIR server unreachable: {e.__class__.__name__}", {}


def fetch_open_orders() -> list[dict]:
    """Screening orders (ServiceRequest) waiting in the EHR, with their patients."""
    if not settings.fhir_base_url:
        return []
    base = settings.fhir_base_url.rstrip("/")
    r = httpx.get(f"{base}/ServiceRequest", params={"code": f"{LOCAL}/procedure|dr-screening", "status": "active",
                                                   "_include": "ServiceRequest:subject", "_count": 100}, timeout=20)
    r.raise_for_status()
    bundle = r.json()
    patients = {f"Patient/{e['resource']['id']}": e["resource"] for e in bundle.get("entry", [])
                if e["resource"]["resourceType"] == "Patient"}
    orders = []
    for e in bundle.get("entry", []):
        res = e["resource"]
        if res["resourceType"] == "ServiceRequest":
            orders.append({"order": res, "patient": patients.get(res["subject"]["reference"])})
    return orders
