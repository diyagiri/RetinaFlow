import os
import sys
import tempfile
from pathlib import Path

import pytest

_tmp = Path(tempfile.mkdtemp(prefix="retinaflow_test_"))
os.environ["RETINAFLOW_DATABASE_URL"] = f"sqlite:///{_tmp / 'test.db'}"
os.environ["RETINAFLOW_STORAGE"] = str(_tmp / "storage")
os.environ["RETINAFLOW_MODEL_DIR"] = str(_tmp / "no_model")       # force the demo engine
os.environ["RETINAFLOW_DEMO_IMAGES"] = str(_tmp / "no_demo_images")  # use synthetic drawings
os.environ["RETINAFLOW_FRONTEND_DIST"] = str(_tmp / "no_dist")
os.environ.pop("FHIR_BASE_URL", None)
os.environ.pop("ORTHANC_URL", None)
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as c:
        yield c
