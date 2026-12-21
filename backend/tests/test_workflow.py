"""End-to-end checks of the screening journey through the API, on synthetic data."""
import io

from PIL import Image


def jpeg(grade=1, eye="R", ungradable=False) -> bytes:
    from app.demo.fundus_synth import synth_fundus
    buf = io.BytesIO()
    synth_fundus(grade, eye, seed=grade, ungradable=ungradable).save(buf, "JPEG")
    return buf.getvalue()


def test_seeded_demo(client):
    assert client.get("/api/health").json() == {"ok": True}
    assert client.get("/api/model").json()["mode"] == "demo"
    wl = client.get("/api/worklist").json()
    assert sum(wl["counts"].values()) > 0
    assert len(client.get("/api/capture/today").json()["pending"]) > 0


def test_capture_to_signed_report(client):
    case = client.get("/api/capture/today").json()["pending"][0]
    sid = case["id"]
    bad = client.post(f"/api/screenings/{sid}/images", data={"eye": "R"},
                      files={"file": ("r.jpg", jpeg(ungradable=True), "image/jpeg")}).json()
    assert bad["quality_label"].startswith("Retake")
    good = client.post(f"/api/screenings/{sid}/images", data={"eye": "R"},
                       files={"file": ("r.jpg", jpeg(3, "R"), "image/jpeg")}).json()
    assert good["quality_label"] == "Good"
    client.post(f"/api/screenings/{sid}/images", data={"eye": "L"},
                files={"file": ("l.jpg", jpeg(1, "L"), "image/jpeg")})
    detail = client.post(f"/api/screenings/{sid}/submit").json()
    assert detail["status"] == "graded"
    assert sum(i["accepted"] for i in detail["images"]) == 2  # the blurred retake was replaced
    assert client.get(f"/api/images/{good['id']}/heatmap").status_code == 200

    # changing the AI suggestion needs a reason
    r = client.post(f"/api/screenings/{sid}/sign", json={"agree": False, "final_grade_right": 4,
                                                          "final_grade_left": 1, "final_dme": False})
    assert r.status_code == 422
    r = client.post(f"/api/screenings/{sid}/sign", json={"agree": False, "final_grade_right": 4, "final_grade_left": 1,
                                                          "final_dme": False, "override_reason": "New vessels at disc"})
    assert r.status_code == 200, r.text
    signed = r.json()
    assert signed["signed"]["referral_urgency"] == "urgent"
    assert signed["signed"]["agreed_with_ai"] is False
    assert signed["referral"]["column"] == "referred"
    pdf = client.get(f"/api/screenings/{sid}/report.pdf")
    assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF"
    msgs = client.get(f"/api/messages?patient_id={signed['patient']['id']}").json()
    assert any(m["kind"] == "result" for m in msgs)
    events = client.get("/api/integration/events").json()
    assert any(f"Screening #{sid}" in e["summary"] for e in events)

    # coordinator moves the referral along
    rid = signed["referral"]["id"]
    assert client.post(f"/api/referrals/{rid}/remind").json()["referral"]["reminders_sent"] == 1
    assert client.patch(f"/api/referrals/{rid}", json={"status": "booked"}).json()["column"] == "booked"
    assert client.patch(f"/api/referrals/{rid}", json={"status": "seen"}).json()["column"] == "seen"


def test_batch_sign_only_confident_normals(client):
    wl = client.get("/api/worklist").json()["tabs"]
    ids = [r["id"] for r in wl["normal"]] + [r["id"] for r in wl["urgent"]][:1]
    res = client.post("/api/worklist/batch-sign", json={"screening_ids": ids}).json()
    assert set(res["signed"]) == {r["id"] for r in wl["normal"]}
    assert all(i in res["skipped"] for i in [r["id"] for r in wl["urgent"]][:1])


def test_dicom_intake_and_camera_replay(client):
    from app.integration.dicom import build_fundus_dicom
    pending = client.get("/api/capture/today").json()["pending"]
    p = pending[0]["patient"]
    dcm = build_fundus_dicom(Image.open(io.BytesIO(jpeg(2, "L"))), p["mrn"], p["name"], "L")
    r = client.post("/api/integration/dicom", content=dcm, headers={"Content-Type": "application/dicom"})
    assert r.status_code == 200, r.text
    assert r.json()["eye"] == "L"
    unknown = build_fundus_dicom(Image.open(io.BytesIO(jpeg())), "NOPE123", "X Y", "R")
    assert client.post("/api/integration/dicom", content=unknown).status_code == 404
    res = client.post("/api/integration/replay-camera?n=2").json()
    assert res["sent"] >= 1 and all(c["status"] == "graded" for c in res["cases"])


def test_dashboard_and_exports(client):
    d = client.get("/api/dashboard").json()
    assert d["signed"] > 0 and d["funnel"][0]["stage"] == "Screened"
    assert 0 <= d["doctor_ai_agreement"] <= 1
    csv = client.get("/api/referrals/export.csv")
    assert csv.status_code == 200 and csv.text.startswith("patient,")
    assert len(client.get("/api/audit").json()) > 0
