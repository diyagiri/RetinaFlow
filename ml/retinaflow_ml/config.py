"""Training configuration: one dataclass, loaded from YAML, overridable from the command line.

Example:
    cfg = load_config("configs/laptop_6gb.yaml", overrides=["epochs=3", "batch_size=8"])
"""
from __future__ import annotations

import dataclasses
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml


@dataclass
class Config:
    # data
    data_root: str = "data/processed_512"          # folder holding manifest.csv and <dataset>/<image>.jpg
    manifest: str = ""                              # defaults to <data_root>/manifest.csv
    split_file: str = "splits/balanced_v2.csv"      # role overrides (scripts/resplit.py); "" = official splits
    train_datasets: list[str] = field(default_factory=lambda: ["aptos2019", "ddr", "deepdrid", "idrid"])
    image_size: int = 384
    ben_graham: bool = False                        # local-mean colour normalisation (Ben Graham, Kaggle 2015)
    max_images: int = 0                             # >0 keeps a random subset per split (smoke tests)

    # model
    backbone: str = "efficientnet_b0"               # any timm name, or "retfound"
    pretrained: bool = True
    retfound_repo: str = "YukunZhou/RETFound_mae_natureCFP"
    retfound_file: str = "RETFound_mae_natureCFP.pth"
    drop_rate: float = 0.3
    freeze_backbone_epochs: int = 0                 # train only the heads for the first N epochs
    init_from: str = ""                             # start from these weights (e.g. after a Colab disconnect)

    # optimisation
    epochs: int = 20
    batch_size: int = 16
    grad_accum_steps: int = 1                       # effective batch = batch_size * grad_accum_steps
    lr: float = 3e-4
    backbone_lr_mult: float = 0.1                   # backbone learns slower than the new heads
    cutpoint_lr_mult: float = 20.0                  # grade cut-points need to travel much further than weights
    weight_decay: float = 1e-4
    warmup_epochs: int = 1
    amp: bool = True                                # mixed precision on CUDA (halves memory)
    balanced_sampling: bool = True
    num_workers: int = 2
    early_stop_patience: int = 5
    seed: int = 42

    # multi-task loss weights
    w_grade: float = 1.0
    w_referable: float = 1.0
    w_quality: float = 0.5
    w_dme: float = 0.5

    # output
    out_dir: str = "runs/default"
    device: str = "auto"                            # auto | cuda | mps | cpu

    @property
    def manifest_path(self) -> Path:
        return Path(self.manifest) if self.manifest else Path(self.data_root) / "manifest.csv"

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def _coerce(value: str, current: Any) -> Any:
    if isinstance(current, bool):
        return value.lower() in {"1", "true", "yes", "y"}
    if isinstance(current, int):
        return int(value)
    if isinstance(current, float):
        return float(value)
    if isinstance(current, list):
        return [v for v in value.split(",") if v]
    return value


def load_config(path: str | Path | None = None, overrides: list[str] | None = None) -> Config:
    cfg = Config()
    if path:
        data = yaml.safe_load(Path(path).read_text()) or {}
        unknown = set(data) - {f.name for f in dataclasses.fields(Config)}
        if unknown:
            raise ValueError(f"unknown config keys in {path}: {sorted(unknown)}")
        for k, v in data.items():
            setattr(cfg, k, v)
    for item in overrides or []:
        key, _, value = item.partition("=")
        if not hasattr(cfg, key):
            raise ValueError(f"unknown config key: {key}")
        setattr(cfg, key, _coerce(value, getattr(cfg, key)))
    return cfg
