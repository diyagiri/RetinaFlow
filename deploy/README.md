# Deploying RetinaFlow (free)

## Live demo on Hugging Face Spaces (free CPU)

1. Create a Space at huggingface.co/new-space: SDK **Docker**, hardware **CPU basic (free)**.
2. Push this repository to the Space, with this front matter at the top of the Space's `README.md`:

   ```yaml
   ---
   title: RetinaFlow
   emoji: 👁️
   sdk: docker
   app_port: 7860
   ---
   ```
   and a root `Dockerfile` containing `deploy/Dockerfile` (copy it to the root of the Space repo).
3. To show the trained model, add `backend/model/retinaflow.onnx` and `model_card.json` to the Space with Git LFS.

The Space resets its disk on restart, so the demo reseeds itself; visitors can also press **Reset demo data**.

## Full simulated hospital on a laptop

`docker compose -f deploy/docker-compose.yml up --build` starts RetinaFlow with a HAPI FHIR server and an
Orthanc PACS. The Integration console then shows both as connected, signed reports are accepted by the
FHIR server (open http://localhost:8080 to browse them), and photos sent to Orthanc by
`simulation/camera_simulator.py --to orthanc` appear on the worklist within seconds.
