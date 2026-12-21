"""Repair the IDRiD test images in an existing processed dataset.

The first build saved IDRiD test images as idrid/IDRiD_001.jpg ..., the same names as the train
images, so the 103 test rows pointed at train pictures. This writes the real test images as
idrid/test_IDRiD_xxx.jpg and updates the manifest.

Usage:
  python scripts/fix_idrid_test.py --idrid-zip B.Disease_Grading.zip --data data/processed_512
(B.Disease_Grading.zip comes from huggingface.co/datasets/MahsaTorki/IDRiD_Dataset)
"""
import argparse
import io
import zipfile
from pathlib import Path

import cv2
import numpy as np
import pandas as pd

from preprocess import crop_to_fundus


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--idrid-zip", type=Path, required=True)
    ap.add_argument("--data", type=Path, default=Path("data/processed_512"))
    ap.add_argument("--size", type=int, default=512)
    args = ap.parse_args()

    manifest = args.data / "manifest.csv"
    m = pd.read_csv(manifest)
    rows = (m.dataset == "idrid") & (m.split == "test")
    z = zipfile.ZipFile(args.idrid_zip)
    folder = "B. Disease Grading/1. Original Images/b. Testing Set/"
    for i in m.index[rows]:
        image_id = m.at[i, "image_id"]
        buf = np.frombuffer(z.read(f"{folder}{image_id}.jpg"), np.uint8)
        img = cv2.imdecode(buf, cv2.IMREAD_COLOR)
        img = cv2.resize(crop_to_fundus(img), (args.size, args.size), interpolation=cv2.INTER_AREA)
        rel = f"idrid/test_{image_id}.jpg"
        cv2.imwrite(str(args.data / rel), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
        m.at[i, "processed_path"] = rel
    m.to_csv(manifest, index=False)
    print(f"fixed {int(rows.sum())} IDRiD test images; duplicates left: {int(m.processed_path.duplicated().sum())}")


if __name__ == "__main__":
    main()
