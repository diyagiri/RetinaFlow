"""Download a small set of real fundus photos for the demo (about 15 MB, under a minute).

Source: DeepDRiD (Liu et al., Patterns 2022), https://github.com/deepdrdoc/DeepDRiD, licensed
CC BY-SA 4.0. Only good-quality photos from the validation split are used, a few per DR grade.
Three extra "technical failure" photos are made by blurring and darkening real ones, to show the
quality check; they are labelled as simulated.

    python simulation/fetch_demo_images.py            # writes simulation/demo_images/
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

RAW = "https://raw.githubusercontent.com/deepdrdoc/DeepDRiD/master/regular_fundus_images/regular-fundus-validation"
PER_GRADE = {0: 8, 1: 6, 2: 6, 3: 6, 4: 5}
SIZE = 512


def crop_square(img: Image.Image) -> Image.Image:
    """Crop to the retina disc and pad to a square, then resize (same idea as ml/scripts/preprocess.py)."""
    arr = np.asarray(img.convert("RGB"))
    mask = arr.mean(axis=2) > 12
    ys, xs = np.where(mask)
    if len(xs) == 0:
        return img.resize((SIZE, SIZE))
    arr = arr[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = arr.shape[:2]
    side = max(h, w)
    out = np.zeros((side, side, 3), np.uint8)
    out[(side - h) // 2:(side - h) // 2 + h, (side - w) // 2:(side - w) // 2 + w] = arr
    return Image.fromarray(out).resize((SIZE, SIZE), Image.LANCZOS)


def get(url: str) -> bytes:
    with urllib.request.urlopen(url, timeout=60) as r:
        return r.read()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "demo_images")
    args = ap.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    rows = list(csv.DictReader(io.StringIO(get(f"{RAW}/regular-fundus-validation.csv").decode())))
    chosen: list[dict] = []
    for grade, n in PER_GRADE.items():
        picks = [r for r in rows if r["image_id"].endswith("1") and r["Overall quality"] == "1"
                 and int(float(r["left_eye_DR_Level"] or r["right_eye_DR_Level"])) == grade]
        chosen += [{**r, "grade": grade} for r in picks[:n]]

    out_rows = []
    for r in chosen:
        pid, iid = r["patient_id"], r["image_id"]
        dest = args.out / f"deepdrid_{iid}.jpg"
        if not dest.exists():
            img = crop_square(Image.open(io.BytesIO(get(f"{RAW}/Images/{pid}/{iid}.jpg"))))
            img.save(dest, quality=92)
        out_rows.append({"file": dest.name, "grade": r["grade"], "quality": 1,
                         "eye": "L" if "_l" in iid else "R", "source": f"DeepDRiD validation {iid}"})
        print(f"  {dest.name}  grade {r['grade']}")

    # simulated technical failures: blurred / dark versions of real photos
    for k, (src, kind) in enumerate([(out_rows[0], "blurred"), (out_rows[9], "dark"), (out_rows[15], "hazy")]):
        img = Image.open(args.out / src["file"])
        if kind == "blurred":
            img = img.filter(ImageFilter.GaussianBlur(10))
        elif kind == "dark":
            img = Image.fromarray((np.asarray(img, np.float32) * 0.22).astype(np.uint8))
        else:
            arr = np.asarray(img.filter(ImageFilter.GaussianBlur(6)), np.float32)
            arr = np.where(arr.mean(axis=2, keepdims=True) > 12, arr * 0.33 + 115, arr)
            img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8))
        name = f"simulated_failure_{kind}.jpg"
        img.save(args.out / name, quality=92)
        out_rows.append({"file": name, "grade": "", "quality": 0, "eye": src["eye"],
                         "source": f"simulated {kind} retake of {src['source']}"})

    for row in out_rows:
        row["sha1"] = hashlib.sha1((args.out / row["file"]).read_bytes()).hexdigest()
    with (args.out / "labels.csv").open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["file", "grade", "quality", "eye", "source", "sha1"])
        w.writeheader()
        w.writerows(out_rows)
    (args.out / "ATTRIBUTION.txt").write_text(
        "Photos from DeepDRiD (Liu R. et al., DeepDRiD: Diabetic Retinopathy Grading and Image Quality Estimation "
        "Challenge, Patterns 2022, doi:10.1016/j.patter.2022.100512), https://github.com/deepdrdoc/DeepDRiD, "
        "licensed CC BY-SA 4.0. Cropped and resized to 512 px; simulated_failure_* files are degraded copies.\n")
    print(f"wrote {len(out_rows)} photos and labels.csv to {args.out}")


if __name__ == "__main__":
    main()
