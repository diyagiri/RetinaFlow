"""Rebuild the train / val / test roles so no split can be "solved" by recognising where a photo came from.

Why: DDR mixes two photo sources, visible in the file names. In the official split, every date-named
photo (20170323...jpg) in train and val is healthy, while all of the disease comes from the 007-... photos.
The date-named photos with disease appear only in test. A model can therefore learn "date-style photo =
healthy", which looks great on val and then misses real disease in test.

What this does
  1. DDR: pools the three official splits and deals them out again 50/20/30 (the official sizes), keeping
     the same mix of source x grade in each. Photos taken on the same day, or with neighbouring 007 numbers,
     stay together because they may show the same patient.
  2. All datasets: when the same picture (identical file bytes) sits in two splits, only the copy in the most
     protected split is kept (test > val > train); the others get the role "excluded".

Messidor-2 is never touched. The result is a small CSV of the rows whose role changes, which
data.load_manifest applies on top of manifest.csv, so the images do not need to be rebuilt or uploaded again.

Usage:
  python scripts/resplit.py --data data/processed_512 --out splits/balanced_v2.csv
"""
import argparse
import hashlib
import sys
from pathlib import Path

import pandas as pd
from sklearn.model_selection import StratifiedGroupKFold

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from retinaflow_ml.data import photo_source  # noqa: E402

FOLD_ROLE = ["train"] * 5 + ["val"] * 2 + ["test_internal"] * 3
PRIORITY = {"test_external": 0, "test_internal": 1, "val": 2, "train": 3}


def ddr_groups(d: pd.DataFrame) -> pd.Series:
    """Photos that may show the same patient: same day, or 007 numbers in the same block of ten."""
    ids = d.image_id.astype(str)
    block = "007-" + (ids.str.extract(r"^007-(\d+)-")[0].astype(float) // 10).astype("Int64").astype(str)
    return block.where(ids.str.startswith("007-"), ids.str[:8])


def new_roles(m: pd.DataFrame, digest: pd.Series, seed: int = 0) -> pd.Series:
    role = m.role.copy()
    d = m[m.dataset == "ddr"]
    strata = photo_source(d) + "/" + d.dr_grade.fillna(5).astype(int).astype(str)
    folds = StratifiedGroupKFold(n_splits=len(FOLD_ROLE), shuffle=True, random_state=seed)
    for k, (_, idx) in enumerate(folds.split(d, strata, ddr_groups(d))):
        role.loc[d.index[idx]] = FOLD_ROLE[k]

    rank = role.map(PRIORITY)
    role[rank > rank.groupby(digest).transform("min")] = "excluded"
    return role


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--data", type=Path, default=Path("data/processed_512"))
    ap.add_argument("--manifest", type=Path, help="defaults to <data>/manifest.csv")
    ap.add_argument("--out", type=Path, default=Path("splits/balanced_v2.csv"))
    ap.add_argument("--seed", type=int, default=0)
    args = ap.parse_args()

    m = pd.read_csv(args.manifest or args.data / "manifest.csv")
    digest = m.processed_path.map(lambda f: hashlib.md5((args.data / f).read_bytes()).hexdigest())
    role = new_roles(m, digest, args.seed)
    changed = role != m.role
    args.out.parent.mkdir(parents=True, exist_ok=True)
    pd.DataFrame({"file": m.processed_path, "role": role})[changed].to_csv(args.out, index=False)
    print(f"{int(changed.sum())} rows change role, {int((role == 'excluded').sum())} duplicate photos excluded")
    print(pd.crosstab([m.dataset, photo_source(m), role], m.dr_grade.fillna(-1).astype(int)).to_string())


if __name__ == "__main__":
    main()
