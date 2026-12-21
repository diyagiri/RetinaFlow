"""Load Synthea synthetic patients with diabetes into the HAPI FHIR server as screening orders.

Synthea (https://github.com/synthetichealth/synthea, free, needs Java 17+) generates realistic
synthetic health records. This script
  1. optionally runs Synthea to create N patients (--generate N),
  2. keeps patients whose records show diabetes,
  3. POSTs each Patient plus a ServiceRequest "diabetic retinopathy screening" order to the FHIR server.
RetinaFlow then pulls the orders with POST /api/integration/sync-orders (button in the Integration console
or automatically in docker compose).

    java -version                                   # needs 17+
    python simulation/load_synthea.py --generate 50 --fhir http://localhost:8080/fhir
    python simulation/load_synthea.py --synthea-output synthea/output/fhir --fhir http://localhost:8080/fhir
"""
from __future__ import annotations

import argparse
import json
import subprocess
import urllib.request
from pathlib import Path

import httpx

JAR_URL = "https://github.com/synthetichealth/synthea/releases/download/master-branch-latest/synthea-with-dependencies.jar"
DIABETES_CODES = {"44054006", "73211009", "46635009", "E11", "E10"}  # SNOMED type 2 / any / type 1, ICD-10
MRN_SYSTEM = "urn:retinaflow:hospital-mrn"
SCREENING = {"system": "https://github.com/diyagiri/RetinaFlow/fhir/CodeSystem/procedure", "code": "dr-screening",
             "display": "Diabetic retinopathy screening (fundus photography)"}


def generate(n: int, workdir: Path) -> Path:
    workdir.mkdir(parents=True, exist_ok=True)
    jar = workdir / "synthea-with-dependencies.jar"
    if not jar.exists():
        print("downloading Synthea (about 150 MB)…")
        urllib.request.urlretrieve(JAR_URL, jar)
    # the diabetes module makes it likely patients have diabetes; ages 40-80 match a screening clinic
    subprocess.run(["java", "-jar", str(jar), "-p", str(n), "-a", "40-80", "-m", "metabolic_syndrome*",
                    "--exporter.fhir.export", "true", "--exporter.baseDirectory", str(workdir / "output")],
                   check=True, cwd=workdir)
    return workdir / "output" / "fhir"


def diabetic_patients(folder: Path):
    for f in sorted(folder.glob("*.json")):
        bundle = json.loads(f.read_text())
        entries = [e["resource"] for e in bundle.get("entry", [])]
        patient = next((r for r in entries if r["resourceType"] == "Patient"), None)
        has_dm = any(r["resourceType"] == "Condition" and any(c.get("code") in DIABETES_CODES
                     for c in r.get("code", {}).get("coding", [])) for r in entries)
        if patient and has_dm:
            yield patient


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--fhir", default="http://localhost:8080/fhir")
    ap.add_argument("--generate", type=int, default=0, help="run Synthea for this many patients first")
    ap.add_argument("--synthea-output", type=Path, default=Path("synthea/output/fhir"))
    ap.add_argument("--max", type=int, default=20, help="orders to create")
    args = ap.parse_args()

    folder = generate(args.generate, Path("synthea")) if args.generate else args.synthea_output
    n = 0
    for pat in diabetic_patients(folder):
        mrn = f"SYN{pat['id'][:8].upper()}"
        pat = {k: v for k, v in pat.items() if k not in ("id", "text", "extension")}
        pat["identifier"] = [{"system": MRN_SYSTEM, "value": mrn}]
        bundle = {"resourceType": "Bundle", "type": "transaction", "entry": [
            {"fullUrl": "urn:uuid:patient", "resource": pat,
             "request": {"method": "PUT", "url": f"Patient?identifier={MRN_SYSTEM}|{mrn}"}},
            {"resource": {"resourceType": "ServiceRequest", "status": "active", "intent": "order",
                          "code": {"coding": [SCREENING], "text": SCREENING["display"]},
                          "subject": {"reference": "urn:uuid:patient"}, "priority": "routine"},
             "request": {"method": "POST", "url": "ServiceRequest"}}]}
        r = httpx.post(args.fhir, json=bundle, headers={"Content-Type": "application/fhir+json"}, timeout=30)
        name = " ".join(pat.get("name", [{}])[0].get("given", []) + [pat.get("name", [{}])[0].get("family", "")])
        print(f"{mrn}  {name:30s} -> {r.status_code}")
        n += 1
        if n >= args.max:
            break
    print(f"created {n} screening orders; click 'Sync orders' in RetinaFlow's Integration console")


if __name__ == "__main__":
    main()
