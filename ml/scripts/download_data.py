"""Download the raw diabetic retinopathy datasets used in this project.

Sources (checked Dec 2026):
  APTOS 2019   - Hugging Face mirror of the 3,662 labelled Kaggle images, split train/val/test
                 (original: kaggle.com/c/aptos2019-blindness-detection)
  IDRiD        - Hugging Face mirror of the official IEEE DataPort release (grading, segmentation, localization)
  Messidor-2   - Hugging Face mirror with the adjudicated 5-class grades (1,744 gradable images)
  DeepDRiD     - official GitHub release (regular fundus + ultra-widefield, DR grade + image quality)
  DDR          - Hugging Face mirror (ctmedtech/DDR-dataset) of the official DR_grading split, 13,673 images
                 (original: github.com/nkicsl/DDR-dataset); needs `pip install huggingface_hub`

Usage:
  python scripts/download_data.py --out data/raw            # everything (~29 GB)
  python scripts/download_data.py --out data/raw --only idrid messidor2
"""
import argparse
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

HF = "https://huggingface.co/datasets"
SOURCES = {
    "aptos": [f"{HF}/MahsaTorki/APTOS-2019_dataset/resolve/main/APTOS%202019.zip"],
    "idrid": [f"{HF}/MahsaTorki/IDRiD_Dataset/resolve/main/{f}"
              for f in ("A.Segmentation.zip", "B.Disease_Grading.zip", "C.Localization.zip")],
    "messidor2": [f"{HF}/sngsfydy/Messidor2/resolve/main/data/{f}.parquet" for f in (
        "train-00000-of-00005-f958d76e75bf705c", "train-00001-of-00005-0fa8361ab05b2a45",
        "train-00002-of-00005-104e7730832fa245", "train-00003-of-00005-cb00a6475ea4a720",
        "train-00004-of-00005-cc2865183f39af37")],
}
DEEPDRID_GIT = "https://github.com/deepdrdoc/DeepDRiD.git"


def fetch(url: str, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and dest.stat().st_size > 0:
        print(f"  have {dest.name}")
        return dest
    print(f"  downloading {dest.name} ...")
    tmp = dest.with_suffix(dest.suffix + ".part")
    urllib.request.urlretrieve(url, tmp)
    tmp.rename(dest)
    return dest


def unzip(path: Path, to: Path) -> None:
    print(f"  extracting {path.name}")
    with zipfile.ZipFile(path) as z:
        z.extractall(to)
    path.unlink()


def messidor_parquet_to_png(folder: Path) -> None:
    """Write Messidor-2 images out of the parquet shards plus a labels.csv."""
    import pandas as pd
    img_dir = folder / "images"
    img_dir.mkdir(exist_ok=True)
    rows = []
    for shard in sorted(folder.glob("*.parquet")):
        df = pd.read_parquet(shard)
        for rec in df.itertuples():
            name = Path(rec.image["path"]).name
            (img_dir / name).write_bytes(rec.image["bytes"])
            rows.append({"image_id": Path(name).stem, "file": f"images/{name}", "dr_grade": int(rec.label)})
        shard.unlink()
    pd.DataFrame(rows).to_csv(folder / "labels.csv", index=False)
    print(f"  wrote {len(rows)} Messidor-2 images")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("data/raw"))
    ap.add_argument("--only", nargs="*", choices=[*SOURCES, "deepdrid", "ddr"])
    args = ap.parse_args()
    wanted = args.only or [*SOURCES, "deepdrid", "ddr"]

    for name in wanted:
        print(f"[{name}]")
        target = args.out / name
        if name == "deepdrid":
            if not (target / "README.md").exists():
                subprocess.run(["git", "clone", "--depth", "1", DEEPDRID_GIT, str(target)], check=True)
            continue
        if name == "ddr":
            from huggingface_hub import snapshot_download
            snapshot_download("ctmedtech/DDR-dataset", repo_type="dataset", local_dir=str(target),
                              allow_patterns=["DR_grading/*"], max_workers=16)
            continue
        for url in SOURCES[name]:
            fname = url.rsplit("/", 1)[-1].replace("%20", "_")
            f = fetch(url, target / fname)
            if f.suffix == ".zip":
                unzip(f, target)
        if name == "messidor2" and any(target.glob("*.parquet")):
            messidor_parquet_to_png(target)


if __name__ == "__main__":
    sys.exit(main())
