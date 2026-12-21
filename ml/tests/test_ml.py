"""Fast CPU checks of the training pieces (no dataset needed)."""
import sys
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
pytest.importorskip("timm")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from retinaflow_ml.config import load_config  # noqa: E402
from retinaflow_ml.metrics import threshold_for_sensitivity, threshold_for_specificity, sens_spec  # noqa: E402
from retinaflow_ml.model import RetinaModel, coral_to_grade, coral_to_probs, multitask_loss  # noqa: E402

CFG = Path(__file__).resolve().parent.parent / "configs"


def test_configs_load():
    for f in CFG.glob("*.yaml"):
        load_config(f)
    cfg = load_config(CFG / "cpu_smoke.yaml", ["epochs=3", "train_datasets=aptos2019,ddr", "amp=false"])
    assert cfg.epochs == 3 and cfg.train_datasets == ["aptos2019", "ddr"] and cfg.amp is False


def test_coral_decoding():
    logits = torch.tensor([[5.0, 5.0, -5.0, -5.0], [-5.0, -5.0, -5.0, -5.0]])
    assert coral_to_grade(logits).tolist() == [2, 0]
    p = coral_to_probs(logits)
    assert torch.allclose(p.sum(1), torch.ones(2), atol=1e-5)
    assert p.argmax(1).tolist() == [2, 0]


def test_model_forward_and_masked_loss():
    cfg = load_config(CFG / "cpu_smoke.yaml")
    model = RetinaModel(cfg)
    out = model(torch.randn(3, 3, 64, 64), return_features=True)
    assert out["grade"].shape == (3, 4) and out["dme"].shape == (3, 3) and out["features"].ndim == 4
    y = {"grade": torch.tensor([2, -1, 0]), "referable": torch.tensor([1, -1, 0]),
         "quality": torch.tensor([1, 0, -1]), "dme": torch.tensor([-1, -1, -1])}
    loss, parts = multitask_loss(out, y, cfg)
    assert torch.isfinite(loss) and "dme" not in parts and set(parts) == {"grade", "referable", "quality"}
    loss.backward()


def test_operating_points():
    rng = np.random.default_rng(0)
    y = rng.integers(0, 2, 2000)
    score = np.clip(y * 0.4 + rng.normal(0.3, 0.2, 2000), 0, 1)
    se, _ = sens_spec(y, score, threshold_for_sensitivity(y, score, 0.95))
    assert se >= 0.95
    _, sp = sens_spec(y, score, threshold_for_specificity(y, score, 0.95))
    assert sp >= 0.95
