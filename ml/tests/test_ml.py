"""Fast CPU checks of the training pieces (no dataset needed)."""
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from PIL import Image

torch = pytest.importorskip("torch")
pytest.importorskip("timm")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from retinaflow_ml.config import load_config  # noqa: E402
from retinaflow_ml.data import load_manifest  # noqa: E402
from retinaflow_ml.evaluate import uncertainty_band  # noqa: E402
from retinaflow_ml.metrics import (confident_normal_cutoff, missed_share, sens_spec, threshold_for_sensitivity,  # noqa: E402
                                  threshold_for_specificity)
from retinaflow_ml.model import RetinaModel, coral_to_grade, coral_to_probs, multitask_loss  # noqa: E402
from retinaflow_ml.train import build_optimizer, train  # noqa: E402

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


def test_confident_normal_cutoff_protects_every_source():
    rng = np.random.default_rng(0)
    # easy source: all healthy, very low scores. hard source: 1 in 5 low scores is a missed patient.
    y = np.r_[np.zeros(2000), rng.random(500) < 0.2, np.ones(500)]
    p = np.r_[rng.uniform(0, 0.1, 2000), rng.uniform(0.02, 0.1, 500), rng.uniform(0.5, 1, 500)]
    src = np.r_[["easy"] * 2000, ["hard"] * 1000]
    lo = confident_normal_cutoff(y, p, src, 0.02)
    hard = (src == "hard") & (p < lo)
    ref, other = (src == "hard") & (y == 1), (src == "hard") & (y == 0)
    share = missed_share((hard & ref).sum() / ref.sum(), (hard & other).sum() / other.sum(), 0.2)
    assert share <= 0.02 or (hard & ref).sum() <= 1
    assert confident_normal_cutoff(y, p, np.full(3000, "all"), 0.05) > lo  # pooled, the misses are hidden
    # more disease in the clinic means a stricter cutoff, never a looser one
    cuts = [confident_normal_cutoff(y, p, np.full(3000, "all"), 0.02, prev) for prev in (0.1, 0.2, 0.45)]
    assert cuts == sorted(cuts, reverse=True) and cuts[0] > cuts[-1]
    assert confident_normal_cutoff(np.ones(100), rng.random(100), np.full(100, "a")) == 0.0
    lo, hi = uncertainty_band(y, p, src)
    assert lo <= hi and y[p > hi].mean() >= 0.98


def test_split_file_overrides_roles(tmp_path):
    m = pd.DataFrame({"dataset": "ddr", "image_id": ["007-1-100", "20170101"], "role": ["train", "val"],
                      "processed_path": ["ddr/a.jpg", "ddr/b.jpg"], "dr_grade": [2, 0], "referable": [1, 0],
                      "quality": 1, "dme": None, "patient_id": None, "eye": None})
    m.to_csv(tmp_path / "manifest.csv", index=False)
    split = tmp_path / "split.csv"
    split.write_text("file,role\nddr/b.jpg,test_internal\n")
    out = load_manifest(tmp_path / "manifest.csv", split)
    assert out.role.tolist() == ["train", "test_internal"] and out.source.tolist() == ["ddr/007", "ddr/dated"]
    split.write_text("file,role\nddr/missing.jpg,val\n")
    with pytest.raises(ValueError):
        load_manifest(tmp_path / "manifest.csv", split)


def test_shipped_split_keeps_messidor_external():
    s = pd.read_csv(CFG.parent / "splits" / "balanced_v2.csv")
    assert s.file.is_unique and not s.file.str.startswith("messidor2/").any()
    assert set(s.role) == {"train", "val", "test_internal", "excluded"}


def test_grade_cutpoints_can_spread():
    """With a clean severity signal, a short training run must be able to output every grade."""
    torch.manual_seed(0)
    cfg = load_config(CFG / "cpu_smoke.yaml", ["lr=0.0003"])
    model = RetinaModel(cfg)
    opt = build_optimizer(model, cfg)
    severity = torch.randint(0, 5, (512,))
    # like real backbone features: the signal is spread over many channels, so the score's scale grows quickly
    x = torch.randn(512, model.backbone.num_features) * 0.3
    x += (severity[:, None] - 2.0) * 0.3 * torch.randn(model.backbone.num_features)
    target = (severity[:, None] > torch.arange(4)).float()
    for _ in range(1500):
        opt.zero_grad()
        torch.nn.functional.binary_cross_entropy_with_logits(model.grade(x), target).backward()
        opt.step()
    assert set(coral_to_grade(model.grade(x)).tolist()) == {0, 1, 2, 3, 4}


def test_training_survives_an_overflowing_batch(tmp_path, monkeypatch):
    """Half precision can push inf into the batch-norm averages while the loss stays finite. Validation then
    returned only NaN and the run crashed at the end of the epoch."""
    rng = np.random.default_rng(0)
    (tmp_path / "ddr").mkdir()
    rows = []
    for i in range(24):
        Image.fromarray(rng.integers(0, 255, (64, 64, 3), dtype=np.uint8)).save(tmp_path / "ddr" / f"{i}.jpg")
        rows.append({"dataset": "ddr", "image_id": f"007-{i}-100", "role": "train" if i < 16 else "val",
                     "processed_path": f"ddr/{i}.jpg", "dr_grade": i % 5, "referable": int(i % 5 >= 2),
                     "quality": i % 2, "dme": None, "patient_id": None, "eye": None})
    pd.DataFrame(rows).to_csv(tmp_path / "manifest.csv", index=False)
    forward, calls = RetinaModel.forward, []

    def overflow_once(self, x, return_features=False):
        out = forward(self, x, return_features)
        calls.append(self.training)
        if len(calls) == 2:
            next(b for n, b in self.named_buffers() if n.endswith("running_var")).data.fill_(float("inf"))
            next(b for n, b in self.named_buffers() if n.endswith("running_mean")).data.fill_(float("nan"))
        return out
    monkeypatch.setattr(RetinaModel, "forward", overflow_once)
    cfg = load_config(CFG / "cpu_smoke.yaml", [f"data_root={tmp_path}", f"out_dir={tmp_path / 'run'}",
                                               "split_file=", "image_size=64"])
    state = torch.load(train(cfg), map_location="cpu", weights_only=False)["model"]
    assert calls[1] and all(torch.isfinite(v).all() for v in state.values())
