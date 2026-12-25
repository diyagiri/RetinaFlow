# RetinaFlow

**A diabetic eye screening workflow, from photo capture to a completed eye-clinic visit.**

Diabetic retinopathy is preventable blindness, and AI can already grade it. Patients are lost in the workflow
around the grading: photos found unusable after the patient has gone home, reading queues where most images are
normal, and referrals nobody tracks. RetinaFlow is a working prototype of the product that runs that workflow for
a hospital screening program, with a real multi-task AI model as its engine.

> Portfolio prototype. Patients are synthetic, the hospital is simulated, and nothing here is a medical device.

| Who | Problem today | What RetinaFlow does |
|---|---|---|
| Technician (Priya) | Bad photos discovered days later; patient recalled | Quality check in seconds with a retake prompt |
| Ophthalmologist (Dr. Rao) | Long unsorted queue, mostly normal; reports typed by hand | Worklist sorted by AI urgency, heatmaps, one-click sign-off, batch sign-off of confident normals |
| Coordinator (Anil) | Referrals tracked in a spreadsheet; no idea who never went | Referral tracker with automatic reminders and overdue alerts |
| Hospital IT | Another system that does not talk to the record system | DICOM in, HL7 FHIR R4 out, audit log |

North-star metric: **referable patients who reach the eye clinic within 30 days, per 1,000 screened.**

![Doctor case review](docs/screenshots/case.png)

## What's in the repo

```
ml/           AI engine: training (PyTorch + timm), evaluation, calibration, ONNX export, Colab notebook
backend/      FastAPI app: quality check, AI triage, sign-off, PDF report, referrals, FHIR and DICOM
frontend/     React + Tailwind app: the 8 product screens
simulation/   demo photos, camera simulator, Synthea loader, clinic-day simulation
deploy/       Dockerfile (Hugging Face Spaces) and docker compose with HAPI FHIR and Orthanc
```

## Run the app on your laptop

Needs Python 3.11+ and Node.js 20+. No GPU. These are the Windows commands (PowerShell, in VS Code's terminal).

```powershell
git clone https://github.com/diyagiri/RetinaFlow.git
cd RetinaFlow
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
python simulation/fetch_demo_images.py
cd frontend; npm install; npm run build; cd ..
cd backend; uvicorn app.main:app --port 8000
```

Open http://localhost:8000. The first start creates a simulated hospital: 90 synthetic patients, eight weeks of
history and today's clinic. Until a trained model is installed, a clearly labelled demo engine stands in for the AI
(the photo quality check is real either way).

For frontend development, run `npm run dev` in `frontend/` and open http://localhost:5173 (it proxies `/api` to port 8000).

## Train the model (free Colab GPU)

1. Put the five data files (`dr_processed_512_part1..4.zip` and `manifest.csv`) in a Google Drive folder `retinaflow/data`.
2. Open [`ml/notebooks/train_colab.ipynb`](ml/notebooks/train_colab.ipynb) in Colab, or in VS Code with the Google Colab
   extension (Select Kernel > Colab > New Colab Server > GPU > T4), and run the cells top to bottom.
3. Download `retinaflow.onnx` and `model_card.json` from `retinaflow/runs/<run>/app_model` in Drive into `backend/model/`,
   then restart the app. The yellow "Demo AI engine" banner disappears and every prediction comes from the model.

Details: [ml/README.md](ml/README.md).

## Hospital integration demo

`docker compose -f deploy/docker-compose.yml up --build` adds a HAPI FHIR server (the hospital record system) and
Orthanc (the PACS). Signed reports go out as FHIR transaction bundles (Patient, Observation per eye, DiagnosticReport
with the PDF, ServiceRequest for the referral); fundus photos come in as DICOM Ophthalmic Photography objects from
`simulation/camera_simulator.py`. `simulation/load_synthea.py` turns Synthea synthetic patients into screening orders.

## Tests

```
cd backend; python -m pytest -q      # API journey, quality check, FHIR bundle, DICOM round trip
cd ml; python -m pytest -q           # model heads, losses, operating points
```

## Data and licences

Training uses five public datasets (21,595 photos from India, China and France): APTOS 2019, DDR (CC BY-NC-SA 4.0),
DeepDRiD (CC BY-SA 4.0), IDRiD (CC BY 4.0) and Messidor-2 (research use; external test only, never trained on).
The demo downloads a few DeepDRiD photos with attribution. The home page photos are stored in
`frontend/src/assets/home/`, with sources and licences in [CREDITS.md](frontend/src/assets/home/CREDITS.md). Cite the original
dataset papers, listed in `ml/README.md`. Code: MIT licence.

## Limits

A prototype for decision support, tested only on public data and simulation. A real launch would need clinical
validation with doctors, ethics approval, medical device clearance (CDSCO in India, FDA in the US), licensed
training data for commercial use, and security review.
