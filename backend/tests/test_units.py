from datetime import datetime

from PIL import Image


def test_quality_check_flags_failures():
    from app.ai.quality import assess
    from app.demo.fundus_synth import synth_fundus
    assert assess(synth_fundus(0, seed=1)).gradable
    assert not assess(synth_fundus(0, seed=1, ungradable=True)).gradable
    assert assess(Image.new("RGB", (512, 512))).label.startswith("Retake")


def test_referral_urgency_rules():
    from app.ai.engine import referral_urgency
    assert referral_urgency(4, False, False) == "urgent"
    assert referral_urgency(3, False, False) == "1_month"
    assert referral_urgency(1, True, False) == "1_month"
    assert referral_urgency(2, False, False) == "6_months"
    assert referral_urgency(0, False, False) == "12_months"
    assert referral_urgency(None, False, True) == "1_month"


def test_categorise():
    from app.ai.engine import DEFAULT_THRESHOLDS as th, categorise
    assert categorise(0, 0.02, 0, True, th) == "normal"
    assert categorise(4, 0.5, 0, True, th) == "urgent"
    assert categorise(1, 0.4, 0, True, th) == "review"
    assert categorise(0, 0.02, 0, False, th) == "ungradable"


def test_fhir_bundle_shape():
    from app.integration.fhir import build_report_bundle
    from app.models import Patient, Screening
    from datetime import date
    p = Patient(id=1, mrn="MDU1", name="Lakshmi Krishnan", sex="F", birth_date=date(1968, 5, 1), phone="+91 9000000000",
                language="ta", diabetes_type="T2", diabetes_years=12)
    s = Screening(id=5, patient=p, status="signed", created_at=datetime.now(), signed_at=datetime.now(),
                  signed_by="Dr. Rao", final_grade_left=1, final_grade_right=3, final_dme=True, final_ungradable=False,
                  referral_urgency="1_month")
    b = build_report_bundle(s)
    types = [e["resource"]["resourceType"] for e in b["entry"]]
    assert b["type"] == "transaction"
    assert types.count("Observation") == 4 and "DiagnosticReport" in types and "ServiceRequest" in types
    assert b["entry"][0]["request"]["url"].startswith("Patient?identifier=")
    report = next(e["resource"] for e in b["entry"] if e["resource"]["resourceType"] == "DiagnosticReport")
    assert "Severe NPDR" in report["conclusion"]


def test_dicom_round_trip():
    from app.integration.dicom import build_fundus_dicom, read_fundus_dicom
    img = Image.new("RGB", (64, 48), (200, 90, 40))
    d = read_fundus_dicom(build_fundus_dicom(img, "MDU9", "Ravi Kumar", "L"))
    assert (d.patient_id, d.laterality, d.patient_name) == ("MDU9", "L", "Ravi Kumar")
    assert d.image.size == (64, 48)
