"""AI engine used by the app.

Two interchangeable engines:
  OnnxEngine  the trained model (ml/ exports backend/model/retinaflow.onnx + model_card.json).
  DemoEngine  used until a model is installed. It is clearly labelled "demo" in the UI. For the bundled
              demo photos it knows the expert grade and simulates a realistic model around it (mostly
              right, sometimes one grade off, less sure near the referral boundary); for any other photo
              it gives a reproducible pseudo-random result. The quality check is real in both modes.

Both return the same dict, so the rest of the app does not care which one is running.
"""
from __future__ import annotations

import csv
import hashlib
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

from ..config import settings
from . import quality as q

GRADE_NAMES = ["No DR", "Mild NPDR", "Moderate NPDR", "Severe NPDR", "Proliferative DR"]
DEFAULT_THRESHOLDS = {"referable_high_sensitivity": 0.30, "referable_high_specificity": 0.75,
                      "uncertain_band": [0.15, 0.70], "quality": 0.5}


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def file_digest(path: Path) -> str:
    return hashlib.sha1(Path(path).read_bytes()).hexdigest()


def categorise(grade: int, p_ref: float, dme_risk: int, gradable: bool, th: dict) -> str:
    """Worklist tab for one eye."""
    lo, _hi = th["uncertain_band"]
    if not gradable:
        return "ungradable"
    if grade >= 3 or dme_risk >= 2 or p_ref >= th["referable_high_specificity"]:
        return "urgent"
    if p_ref < lo and grade <= 1:
        return "normal"
    return "review"


# ---------------------------------------------------------------- heatmaps
_ANCHORS = np.array([[0, 0, 0], [80, 18, 123], [190, 55, 82], [252, 140, 40], [252, 255, 164]], dtype=np.float32)


def colormap(x: np.ndarray) -> np.ndarray:
    """Map 0..1 to an inferno-like RGB ramp."""
    x = np.clip(x, 0, 1) * (len(_ANCHORS) - 1)
    i = np.minimum(x.astype(int), len(_ANCHORS) - 2)
    t = (x - i)[..., None]
    return _ANCHORS[i] * (1 - t) + _ANCHORS[i + 1] * t


def overlay(img: Image.Image, heat: np.ndarray, out_path: Path) -> Path:
    """Outline the areas that drove the result and tint them only lightly, so the finding stays visible."""
    base = img.convert("RGB").resize((512, 512))
    heat_img = Image.fromarray((np.clip(heat, 0, 1) * 255).astype(np.uint8)).resize((512, 512), Image.BICUBIC)
    h = np.asarray(heat_img, dtype=np.float32) / 255
    rgb = np.asarray(base, dtype=np.float32)
    h = np.where(rgb.max(axis=2) > 12, h, 0)  # nothing to explain in the black surround
    alpha = (np.clip((h - 0.15) / 0.6, 0, 1) * 0.22)[..., None]
    out = rgb * (1 - alpha) + colormap(h) * alpha
    if h.max() > 0.15:
        hot = Image.fromarray(((h >= 0.5 * h.max()) * 255).astype(np.uint8))
        edge = (np.asarray(hot) > 0) & (np.asarray(hot.filter(ImageFilter.MinFilter(5))) == 0)
        out[edge] = (255, 235, 90)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    Image.fromarray(out.astype(np.uint8)).save(out_path, quality=90)
    return out_path


def lesion_saliency(img: Image.Image) -> np.ndarray:
    """Demo heatmap: small dark spots (haemorrhages, microaneurysms) and bright spots (exudates) found
    by local contrast on the green channel, with the optic disc suppressed. Not a model explanation."""
    g = img.convert("RGB").resize((256, 256)).getchannel("G")
    arr = np.asarray(g, dtype=np.float32)
    bg = np.asarray(g.filter(ImageFilter.GaussianBlur(8)), dtype=np.float32)
    diff = np.abs(arr - bg)
    yy, xx = np.mgrid[0:256, 0:256]
    # ignore the bright rim of the retina disc and anything outside it
    mask = (arr > 10) & (np.hypot(yy - 128, xx - 128) < 128 * 0.85)
    disc = np.asarray(g.filter(ImageFilter.GaussianBlur(12)), dtype=np.float32)
    diff[disc > np.quantile(disc[mask], 0.99) if mask.any() else disc > 255] = 0
    diff[~mask] = 0
    # keep the strongest responses, then smooth into blobs
    thr = np.quantile(diff[mask], 0.97) if mask.any() else 0
    spots = np.where(diff > thr, diff, 0)
    blob = Image.fromarray(np.clip(spots * 4, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(6))
    h = np.asarray(blob, dtype=np.float32)
    return h / h.max() if h.max() > 0 else h


# ---------------------------------------------------------------- engines
class BaseEngine:
    mode = "base"
    name = ""
    thresholds = DEFAULT_THRESHOLDS

    def info(self) -> dict:
        return {"mode": self.mode, "name": self.name, "thresholds": self.thresholds}

    def _finish(self, img: Image.Image, grade_probs: np.ndarray, p_ref: float, p_gradable: float,
                dme_probs: np.ndarray, heat: np.ndarray, heatmap_path: Path) -> dict:
        qr = q.assess(img)
        gradable = qr.gradable and p_gradable >= self.thresholds["quality"]
        label = qr.label
        if qr.gradable and not gradable:
            label = "Retake: low quality (AI)"
        # the grade the evaluation reports: how many "worse than grade k" probabilities pass 50%
        grade = int(np.sum(1 - np.cumsum(grade_probs)[:-1] > 0.5))
        dme_risk = int(np.argmax(dme_probs))
        lo, hi = self.thresholds["uncertain_band"]
        result = {
            "mode": self.mode,
            "model": self.name,
            "grade": grade,
            "grade_name": GRADE_NAMES[grade],
            "grade_probs": [round(float(p), 4) for p in grade_probs],
            "p_referable": round(float(p_ref), 4),
            "referable": bool(p_ref >= self.thresholds["referable_high_sensitivity"]),
            "dme_risk": dme_risk,
            "p_dme": round(float(1 - dme_probs[0]), 4),
            "p_gradable": round(float(p_gradable), 4),
            "confidence": round(float(max(p_ref, 1 - p_ref)), 4),
            "uncertain": bool(lo <= p_ref <= hi),
            "quality": {"label": label, "score": round(qr.score, 3), "gradable": gradable,
                        "issues": qr.issues, "stats": {k: round(v, 2) for k, v in qr.stats.items()}},
        }
        result["category"] = categorise(grade, p_ref, dme_risk, gradable, self.thresholds)
        overlay(img, heat, heatmap_path)
        return result

    def analyze(self, path: Path, heatmap_path: Path) -> dict:
        raise NotImplementedError


class OnnxEngine(BaseEngine):
    mode = "model"

    def __init__(self, model_dir: Path):
        import onnxruntime as ort
        self.card = json.loads((model_dir / "model_card.json").read_text())
        self.session = ort.InferenceSession(str(model_dir / "retinaflow.onnx"), providers=["CPUExecutionProvider"])
        self.name = self.card.get("name", "RetinaFlow model")
        self.thresholds = {**DEFAULT_THRESHOLDS, **self.card.get("thresholds", {})}
        self.cam_w = np.asarray(self.card["cam_weights"], dtype=np.float32)

    def info(self) -> dict:
        return {**super().info(), "metrics": self.card.get("metrics", {}), "trained_on": self.card.get("trained_on")}

    def _prep(self, img: Image.Image) -> np.ndarray:
        s = self.card["image_size"]
        img = img.convert("RGB")
        if self.card.get("ben_graham"):
            blur = img.filter(ImageFilter.GaussianBlur(radius=img.width / 30))
            a, b = np.asarray(img, np.int16), np.asarray(blur, np.int16)
            img = Image.fromarray(np.clip(4 * a - 4 * b + 128, 0, 255).astype(np.uint8))
        x = np.asarray(img.resize((s, s), Image.BILINEAR), dtype=np.float32) / 255
        x = (x - np.asarray(self.card["mean"], np.float32)) / np.asarray(self.card["std"], np.float32)
        return x.transpose(2, 0, 1)[None]

    def analyze(self, path: Path, heatmap_path: Path) -> dict:
        img = Image.open(path).convert("RGB")
        x = self._prep(img)
        outs = [self.session.run(None, {"image": xi})
                for xi in (x, x[..., ::-1].copy())]  # flip test-time augmentation
        grade_l = np.mean([o[0][0] for o in outs], axis=0)
        ref_l = float(np.mean([o[1][0] for o in outs]))
        qual_l = float(np.mean([o[2][0] for o in outs]))
        dme_l = np.mean([o[3][0] for o in outs], axis=0)
        feats = (outs[0][4][0] + outs[1][4][0][..., ::-1]) / 2  # (C, h, w), flipped pass turned back
        p_gt = np.minimum.accumulate(sigmoid(grade_l))
        grade_probs = np.clip(np.concatenate([[1.0], p_gt]) - np.concatenate([p_gt, [0.0]]), 0, 1)
        p_ref = float(sigmoid(ref_l / self.card.get("temperature", 1.0)))
        dme = np.exp(dme_l - dme_l.max())
        dme /= dme.sum()
        cam = np.maximum(np.tensordot(self.cam_w, feats, axes=1), 0)
        cam = cam / cam.max() if cam.max() > 0 else cam
        return self._finish(img, grade_probs, p_ref, float(sigmoid(qual_l)), dme, cam * max(p_ref, 0.3), heatmap_path)


@lru_cache(maxsize=1)
def demo_labels() -> dict[str, dict]:
    """sha1 of each bundled demo photo -> its expert labels (from simulation/demo_images/labels.csv)."""
    path = settings.demo_images_dir / "labels.csv"
    if not path.exists():
        return {}
    out = {}
    with path.open() as f:
        for row in csv.DictReader(f):
            if row.get("sha1"):
                out[row["sha1"]] = row
    return out


class DemoEngine(BaseEngine):
    mode = "demo"
    name = "Demo engine (no trained model installed)"

    def analyze(self, path: Path, heatmap_path: Path, true_grade: int | None = None) -> dict:
        img = Image.open(path).convert("RGB")
        digest = file_digest(path)
        label = demo_labels().get(digest)
        if true_grade is None and label and label.get("grade") not in (None, ""):
            true_grade = int(float(label["grade"]))
        rng = np.random.default_rng(int(digest[:8], 16))
        if true_grade is None:  # unknown photo: plausible screening mix, mostly normal
            true_grade = int(rng.choice(5, p=[0.62, 0.12, 0.16, 0.04, 0.06]))
        # a realistic model: right ~80% of the time, otherwise one grade off
        pred = true_grade
        r = rng.random()
        if r < 0.10:
            pred = max(true_grade - 1, 0)
        elif r < 0.20:
            pred = min(true_grade + 1, 4)
        logits = -0.9 * (np.arange(5) - pred) ** 2 + rng.normal(0, 0.35, 5)
        grade_probs = np.exp(logits) / np.exp(logits).sum()
        p_ref = float(grade_probs[2:].sum())
        p_ref = float(np.clip(p_ref + rng.normal(0, 0.05), 0.01, 0.99))
        p_gradable = float(np.clip(0.9 + rng.normal(0, 0.05), 0, 1))
        if label and label.get("quality") == "0":
            p_gradable = float(np.clip(0.35 + rng.normal(0, 0.1), 0, 1))
        dme_risk = 2 if pred >= 3 and rng.random() < 0.5 else (1 if pred == 2 and rng.random() < 0.25 else 0)
        dme_probs = np.full(3, 0.05)
        dme_probs[dme_risk] = 0.9
        heat = lesion_saliency(img) * (0.25 + 0.75 * p_ref)
        return self._finish(img, grade_probs, p_ref, p_gradable, dme_probs, heat, heatmap_path)


_engine: BaseEngine | None = None


def get_engine() -> BaseEngine:
    global _engine
    if _engine is None:
        model_dir = settings.model_dir
        if (model_dir / "retinaflow.onnx").exists() and (model_dir / "model_card.json").exists():
            _engine = OnnxEngine(model_dir)
        else:
            _engine = DemoEngine()
    return _engine


def set_engine(engine: BaseEngine | None) -> None:
    global _engine
    _engine = engine


def patient_category(results: list[dict]) -> tuple[str, float, int | None, bool | None]:
    """Screening-level triage from the accepted photos (the worse eye decides)."""
    if not results:
        return "ungradable", 0.0, None, None
    order = {"urgent": 3, "ungradable": 2, "review": 1, "normal": 0}
    cat = max((r["category"] for r in results), key=order.__getitem__)
    gradable = [r for r in results if r["quality"]["gradable"]]
    grade = max((r["grade"] for r in gradable), default=None)
    p_ref = max((r["p_referable"] for r in gradable), default=0.0)
    referable = any(r["referable"] for r in gradable) if gradable else None
    priority = order[cat] + p_ref + (grade or 0) / 10
    return cat, round(priority, 4), grade, referable


def referral_urgency(grade: int | None, dme: bool, ungradable: bool) -> str:
    """Follow-up interval from the signed grade, after common national screening guidance
    (simplified for the prototype): PDR urgent; severe NPDR or DME within a month; moderate NPDR
    within 6 months; mild or none rescreen in 12 months; ungradable photo needs an eye exam within a month."""
    if ungradable:
        return "1_month"
    if grade is None:
        return "12_months"
    if grade >= 4:
        return "urgent"
    if grade == 3 or dme:
        return "1_month"
    if grade == 2:
        return "6_months"
    return "12_months"


URGENCY_LABEL = {"urgent": "Urgent (within 1 week)", "1_month": "Within 1 month",
                 "6_months": "Within 6 months", "12_months": "Rescreen in 12 months"}
URGENCY_DAYS = {"urgent": 7, "1_month": 30, "6_months": 180, "12_months": 365}


