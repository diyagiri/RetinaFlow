"""Fast photo-quality check that runs at the camera before the patient leaves.

Image statistics catch the common technical failures in under a second on a CPU:
  blurred         low sharpness (variance of the Laplacian on the green channel)
  too dark        retina mean brightness low (small pupil, poor illumination)
  overexposed     retina washed out
  poor field      retina covers too little of the frame (off-centre, eyelid, wrong field)
  possible cataract  hazy, low-contrast but not dark: a media opacity that a retake will not fix

When the trained model is installed its quality head is combined with these checks (see engine.py).
Checked on 400 DeepDRiD photos with expert quality labels: sharpness alone separates good from poor
photos with AUC 0.70, and the thresholds below flag about one in five expert-rejected photos while
passing 96% of good ones. DeepDRiD's "poor" label is strict, so the trained quality head is what
catches the subtler failures; these rules catch the gross ones instantly, even with no model installed.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
from PIL import Image

SIZE = 512


@dataclass
class QualityResult:
    label: str                      # Good | Retake: blurred | Retake: too dark | Retake: overexposed |
                                    # Retake: poor field | Possible cataract
    score: float                    # 0 (unusable) .. 1 (excellent)
    gradable: bool
    issues: list[str] = field(default_factory=list)
    stats: dict = field(default_factory=dict)


def _laplacian_var(g: np.ndarray, mask: np.ndarray) -> float:
    lap = (-4 * g[1:-1, 1:-1] + g[:-2, 1:-1] + g[2:, 1:-1] + g[1:-1, :-2] + g[1:-1, 2:])
    m = mask[1:-1, 1:-1]
    return float(lap[m].var()) if m.any() else 0.0


def image_stats(img: Image.Image) -> dict:
    rgb = np.asarray(img.convert("RGB").resize((SIZE, SIZE)), dtype=np.float32)
    gray = rgb.mean(axis=2)
    mask = gray > 15
    # erode the mask a little so the bright rim of the disc does not count as "sharp"
    inner = mask.copy()
    for shift in (8, -8):
        inner &= np.roll(mask, shift, axis=0) & np.roll(mask, shift, axis=1)
    green = rgb[..., 1]
    area = float(mask.mean())
    if not inner.any():
        return {"area": area, "brightness": 0.0, "contrast": 0.0, "sharpness": 0.0}
    vals = green[inner]
    return {
        "area": area,
        "brightness": float(gray[inner].mean()),
        "contrast": float(vals.std()),
        "sharpness": _laplacian_var(green, inner),
    }


def assess(img: Image.Image) -> QualityResult:
    s = image_stats(img)
    issues: list[str] = []
    if s["area"] < 0.35:
        issues.append("poor field")
    if s["brightness"] < 40:
        issues.append("too dark")
    elif s["brightness"] > 200:
        issues.append("overexposed")
    if s["sharpness"] < 9.0:
        issues.append("blurred")
    hazy = s["contrast"] < 12 and s["brightness"] >= 60 and s["sharpness"] < 9.0

    # one 0-1 score for sorting and display
    parts = [
        min(s["area"] / 0.6, 1.0),
        min(max((s["brightness"] - 25) / 60, 0), 1.0) * (1.0 if s["brightness"] <= 200 else 0.6),
        min(s["sharpness"] / 20.0, 1.0),
        min(s["contrast"] / 25.0, 1.0),
    ]
    score = float(np.clip(np.prod(parts) ** (1 / len(parts)), 0, 1))

    if hazy and "too dark" not in issues:
        return QualityResult("Possible cataract", score, False, issues + ["hazy media"], s)
    for issue in ("too dark", "blurred", "overexposed", "poor field"):
        if issue in issues:
            return QualityResult(f"Retake: {issue}", score, False, issues, s)
    return QualityResult("Good", score, True, issues, s)
