"""Manifest-driven dataset for multi-task DR training.

Every image row carries up to four labels; a missing label is stored as -1 and masked out of the loss:
  grade      ICDR 0-4 (empty for DDR's ungradable photos)
  referable  grade >= 2 or any macular edema (1/0)
  quality    1 = gradable, 0 = ungradable (DeepDRiD overall quality, DDR grade-5 flag)
  dme        IDRiD risk of macular edema 0-2
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pandas as pd
import torch
from PIL import Image, ImageFilter
from torch.utils.data import Dataset, WeightedRandomSampler
from torchvision.transforms import v2 as T

IMAGENET_MEAN = (0.485, 0.456, 0.406)
IMAGENET_STD = (0.229, 0.224, 0.225)
TARGETS = ("grade", "referable", "quality", "dme")


def photo_source(m: pd.DataFrame) -> pd.Series:
    """Where a photo came from. DDR mixes two sources (007-... and date-named files) with very
    different amounts of disease, so they are scored separately; other datasets are one source each."""
    ids = m.image_id.astype(str)
    ddr = pd.Series(np.where(ids.str.startswith("007-"), "ddr/007", "ddr/dated"), index=m.index)
    return ddr.where(m.dataset == "ddr", m.dataset)


def load_manifest(path: Path, split_file: str | Path = "") -> pd.DataFrame:
    """Read the manifest. split_file (relative paths start at ml/) overrides the role of the listed
    files; see scripts/resplit.py for why the official DDR split is not used."""
    m = pd.read_csv(path)
    # Early builds saved IDRiD test images under the same file names as IDRiD train images
    # (both are IDRiD_001.jpg ...), so those test rows point at the wrong picture. Drop any row
    # whose file is shared, keeping the first (train) one, until the data is rebuilt with
    # scripts/fix_idrid_test.py.
    shared = m.processed_path.duplicated(keep="first")
    if shared.any():
        print(f"warning: dropping {int(shared.sum())} rows that share an image file "
              f"({m[shared].dataset.unique().tolist()}); run scripts/fix_idrid_test.py to restore them")
        m = m[~shared]
    if split_file:
        split_path = Path(split_file)
        if not split_path.is_absolute():
            split_path = Path(__file__).resolve().parent.parent / split_path
        new_role = pd.read_csv(split_path).set_index("file").role
        unknown = ~new_role.index.isin(m.processed_path)
        if unknown.any():
            raise ValueError(f"{int(unknown.sum())} files in {split_path.name} are not in {path}; "
                             "use the manifest.csv that includes the IDRiD test fix")
        m = m.assign(role=m.processed_path.map(new_role).fillna(m.role))
    out = pd.DataFrame({
        "dataset": m.dataset,
        "source": photo_source(m),
        "image_id": m.image_id.astype(str),
        "role": m.role,
        "file": m.processed_path,
        "grade": m.dr_grade.fillna(-1).astype(int),
        "referable": m.referable.fillna(-1).astype(int),
        "quality": m.quality.fillna(-1).astype(int),
        "dme": m.dme.fillna(-1).astype(int),
        "patient_id": m.patient_id,
        "eye": m.eye,
    })
    return out


def select(m: pd.DataFrame, roles: list[str], datasets: list[str] | None = None,
           max_images: int = 0, seed: int = 0) -> pd.DataFrame:
    df = m[m.role.isin(roles)]
    if datasets:
        df = df[df.dataset.isin(datasets)]
    if max_images and len(df) > max_images:
        df = df.sample(max_images, random_state=seed)
    return df.reset_index(drop=True)


class BenGraham:
    """Subtract the local average colour so lesions stand out and cameras look alike."""

    def __init__(self, sigma_frac: float = 1 / 30):
        self.sigma_frac = sigma_frac

    def __call__(self, img: Image.Image) -> Image.Image:
        blur = img.filter(ImageFilter.GaussianBlur(radius=img.width * self.sigma_frac))
        a = np.asarray(img, dtype=np.int16)
        b = np.asarray(blur, dtype=np.int16)
        out = np.clip(4 * a - 4 * b + 128, 0, 255).astype(np.uint8)
        return Image.fromarray(out)


def build_transforms(image_size: int, train: bool, ben_graham: bool = False) -> T.Compose:
    pre = [BenGraham()] if ben_graham else []
    if train:
        aug = [
            T.RandomResizedCrop(image_size, scale=(0.85, 1.0), ratio=(0.95, 1.05)),
            T.RandomHorizontalFlip(),
            T.RandomVerticalFlip(),
            T.RandomRotation(180),
            T.ColorJitter(brightness=0.2, contrast=0.2, saturation=0.1, hue=0.02),
        ]
    else:
        aug = [T.Resize(image_size), T.CenterCrop(image_size)]
    return T.Compose(pre + [T.ToImage()] + aug + [
        T.ToDtype(torch.float32, scale=True),
        T.Normalize(IMAGENET_MEAN, IMAGENET_STD),
    ])


class FundusDataset(Dataset):
    def __init__(self, df: pd.DataFrame, root: Path, transform: T.Compose):
        self.df = df.reset_index(drop=True)
        self.root = Path(root)
        self.transform = transform

    def __len__(self) -> int:
        return len(self.df)

    def __getitem__(self, i: int):
        row = self.df.iloc[i]
        img = Image.open(self.root / row.file).convert("RGB")
        x = self.transform(img)
        y = {k: torch.tensor(int(row[k])) for k in TARGETS}
        return x, y


def balanced_sampler(df: pd.DataFrame) -> WeightedRandomSampler:
    """Sample each DR grade (and the ungradable group) about equally often, softened by a square root
    so rare grades are boosted without repeating the same few images every batch."""
    key = df.grade.where(df.grade >= 0, other=5)
    freq = key.map(key.value_counts())
    weights = 1.0 / np.sqrt(freq.to_numpy(dtype=np.float64))
    return WeightedRandomSampler(torch.as_tensor(weights), num_samples=len(df), replacement=True)
