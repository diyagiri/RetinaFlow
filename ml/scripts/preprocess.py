"""Crop every fundus photo to the retina disc, pad to a square and resize.

This removes the black border and camera-specific framing so images from
different datasets look alike. Colour normalisation (Ben Graham local-mean
subtraction, CLAHE) is applied later in the training transforms, so the
saved images stay close to the originals and other choices can be tried.

Usage:
  python scripts/preprocess.py --raw data/raw --manifest data/manifest.csv --out data/processed_512 --size 512
Writes <out>/<dataset>/<image_id>.jpg (<split>_<image_id>.jpg where ids repeat across splits) and adds a `processed_path` column to the manifest copy in <out>.
"""
import argparse
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path

import cv2
import numpy as np
import pandas as pd


def crop_to_fundus(img: np.ndarray, thresh: int = 12) -> np.ndarray:
    """Crop to the retina disc (largest region brighter than `thresh`), then pad to a centred square."""
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    mask = (gray > thresh).astype(np.uint8)
    if mask.sum() < 0.05 * mask.size:  # almost black image: keep as is
        return img
    # The retina is the largest bright blob; ignore camera notches and text outside it.
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    x, y, w, h = cv2.boundingRect(max(contours, key=cv2.contourArea))
    img = img[y:y + h, x:x + w]
    h, w = img.shape[:2]
    side = max(h, w)
    top, left = (side - h) // 2, (side - w) // 2
    return cv2.copyMakeBorder(img, top, side - h - top, left, side - w - left, cv2.BORDER_CONSTANT, value=0)


def process_one(row: tuple, raw: Path, out: Path, size: int) -> str:
    dataset, name, path = row
    dest = out / dataset / f"{name}.jpg"
    if not dest.exists():
        img = cv2.imread(str(raw / path), cv2.IMREAD_COLOR)
        if img is None:
            raise RuntimeError(f"could not read {raw / path}")
        img = cv2.resize(crop_to_fundus(img), (size, size), interpolation=cv2.INTER_AREA)
        dest.parent.mkdir(parents=True, exist_ok=True)
        cv2.imwrite(str(dest), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
    return f"{dataset}/{name}.jpg"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, default=Path("data/raw"))
    ap.add_argument("--manifest", type=Path, default=Path("data/manifest.csv"))
    ap.add_argument("--out", type=Path, default=Path("data/processed_512"))
    ap.add_argument("--size", type=int, default=512)
    ap.add_argument("--workers", type=int, default=4)
    args = ap.parse_args()

    m = pd.read_csv(args.manifest)
    # IDRiD reuses names across splits (train and test both have IDRiD_001), so prefix the split
    # whenever an image_id is not unique within its dataset.
    dup = m.duplicated(["dataset", "image_id"], keep=False)
    name = m.image_id.astype(str).where(~dup, m.split + "_" + m.image_id.astype(str))
    rows = list(zip(m.dataset, name, m.path))
    fn = partial(process_one, raw=args.raw, out=args.out, size=args.size)
    with ProcessPoolExecutor(args.workers) as ex:
        m["processed_path"] = list(ex.map(fn, rows, chunksize=32))
    m.to_csv(args.out / "manifest.csv", index=False)
    print(f"processed {len(m)} images into {args.out}")


if __name__ == "__main__":
    main()
