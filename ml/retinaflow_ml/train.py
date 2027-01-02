"""Train the multi-task model.

    python -m retinaflow_ml.train --config configs/colab_t4.yaml
    python -m retinaflow_ml.train --config configs/cpu_smoke.yaml --set epochs=1 max_images=64

Writes to cfg.out_dir: best.pt (weights + config), last.pt, history.csv, config.yaml.
Validation uses the `val` role only; the test sets are never touched here.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import time
from pathlib import Path

import numpy as np
import pandas as pd
import torch
import yaml
from torch.utils.data import DataLoader

from .config import Config, load_config
from .data import FundusDataset, balanced_sampler, build_transforms, load_manifest, select
from .metrics import qwk, safe_auc
from .model import RetinaModel, coral_to_grade, multitask_loss


def pick_device(name: str) -> torch.device:
    if name != "auto":
        return torch.device(name)
    if torch.cuda.is_available():
        return torch.device("cuda")
    if getattr(torch.backends, "mps", None) and torch.backends.mps.is_available():
        return torch.device("mps")
    return torch.device("cpu")


def seed_everything(seed: int) -> None:
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def make_loader(ds, batch_size: int, num_workers: int, sampler=None, shuffle: bool = False) -> DataLoader:
    return DataLoader(ds, batch_size=batch_size, sampler=sampler, shuffle=shuffle and sampler is None,
                      num_workers=num_workers, pin_memory=torch.cuda.is_available(),
                      persistent_workers=num_workers > 0, drop_last=False)


class NormStats:
    """Keeps a good copy of the batch-norm running averages.

    Half precision can overflow on a batch. GradScaler then protects the weights, but the forward pass has
    already written the bad values into the running averages. Training never reads those, so the loss looks
    normal, and every validation output turns into NaN."""

    def __init__(self, model: torch.nn.Module):
        self.buffers = [b for b in model.buffers() if b.is_floating_point()]
        self.saved = [b.clone() for b in self.buffers]

    @torch.no_grad()
    def keep_or_restore(self) -> bool:
        """Save the current averages if they are all finite; otherwise go back to the last good copy."""
        ok = not self.buffers or bool(torch.stack([torch.isfinite(b).all() for b in self.buffers]).all())
        src, dst = (self.buffers, self.saved) if ok else (self.saved, self.buffers)
        for a, b in zip(src, dst):
            b.copy_(a)
        return ok


@torch.no_grad()
def predict(model: RetinaModel, loader: DataLoader, device: torch.device, tta: bool = False) -> dict[str, np.ndarray]:
    """Raw head outputs for every image in loader order. With tta, average with a horizontal flip.
    Always runs in full precision: scoring needs little memory, and half precision can overflow to NaN."""
    model.eval()
    acc: dict[str, list] = {k: [] for k in ("grade", "referable", "quality", "dme")}
    for x, _ in loader:
        x = x.to(device, non_blocking=True)
        out = model(x)
        if tta:
            flipped = model(torch.flip(x, dims=[3]))
            out = {k: (out[k] + flipped[k]) / 2 for k in out}
        for k in acc:
            acc[k].append(out[k].float().cpu())
    raw = {k: torch.cat(v).numpy() for k, v in acc.items()}
    bad = {k: int((~np.isfinite(v).reshape(len(v), -1).all(1)).sum()) for k, v in raw.items()}
    if any(bad.values()):
        raise RuntimeError(f"the model gave invalid (NaN or infinite) outputs; photos affected per head: {bad} "
                           f"of {len(raw['grade'])}")
    return raw


def val_metrics(df: pd.DataFrame, raw: dict[str, np.ndarray]) -> dict[str, float]:
    res: dict[str, float] = {}
    g = df.grade.to_numpy()
    m = g >= 0
    if m.any():
        res["qwk"] = qwk(g[m], coral_to_grade(torch.from_numpy(raw["grade"][m])).numpy())
    for key in ("referable", "quality"):
        t = df[key].to_numpy()
        m = t >= 0
        if m.any():
            res[f"{key}_auc"] = safe_auc(t[m], raw[key][m])
    # model selection score: grading agreement and the referral decision matter most
    parts = [v for k, v in res.items() if k in ("qwk", "referable_auc") and not math.isnan(v)]
    res["score"] = float(np.mean(parts)) if parts else 0.0
    return res


def build_optimizer(model: RetinaModel, cfg: Config) -> torch.optim.Optimizer:
    # The four grade cut-points all start at 0 and must spread several units apart, but Adam moves a weight by
    # at most about `lr` per step. At the normal rate they never get there, and the model can hardly ever
    # answer "mild" or "severe". They get their own, faster rate.
    cuts = model.grade.bias
    heads = [p for p in model.head_parameters() if p is not cuts]
    return torch.optim.AdamW([
        {"params": list(model.backbone_parameters()), "lr": cfg.lr * cfg.backbone_lr_mult},
        {"params": heads, "lr": cfg.lr},
        {"params": [cuts], "lr": cfg.lr * cfg.cutpoint_lr_mult, "weight_decay": 0.0},
    ], weight_decay=cfg.weight_decay)


def lr_lambda(cfg: Config, steps_per_epoch: int):
    warm = max(cfg.warmup_epochs * steps_per_epoch, 1)
    total = max(cfg.epochs * steps_per_epoch, warm + 1)

    def f(step: int) -> float:
        if step < warm:
            return (step + 1) / warm
        return 0.5 * (1 + math.cos(math.pi * (step - warm) / (total - warm)))
    return f


def train(cfg: Config) -> Path:
    seed_everything(cfg.seed)
    device = pick_device(cfg.device)
    out_dir = Path(cfg.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "config.yaml").write_text(yaml.safe_dump(cfg.to_dict(), sort_keys=False))
    print(f"device: {device}" + (f" ({torch.cuda.get_device_name(0)})" if device.type == "cuda" else ""))

    m = load_manifest(cfg.manifest_path, cfg.split_file)
    train_df = select(m, ["train"], cfg.train_datasets, cfg.max_images, cfg.seed)
    val_df = select(m, ["val"], cfg.train_datasets, cfg.max_images, cfg.seed)
    print(f"train {len(train_df)} images, val {len(val_df)} images")
    print(train_df.groupby("dataset").size().to_string())

    root = Path(cfg.data_root)
    train_ds = FundusDataset(train_df, root, build_transforms(cfg.image_size, True, cfg.ben_graham))
    val_ds = FundusDataset(val_df, root, build_transforms(cfg.image_size, False, cfg.ben_graham))
    sampler = balanced_sampler(train_df) if cfg.balanced_sampling else None
    train_loader = make_loader(train_ds, cfg.batch_size, cfg.num_workers, sampler, shuffle=True)
    val_loader = make_loader(val_ds, cfg.batch_size * 2, cfg.num_workers)

    model = RetinaModel(cfg)
    if cfg.init_from:
        state = torch.load(cfg.init_from, map_location="cpu", weights_only=False)
        if state["config"].get("split_file", "") != cfg.split_file:
            raise SystemExit(f"{cfg.init_from} was trained on a different train/test split, so it has already seen "
                             "some of the current test photos. Start from scratch (RESUME = False).")
        model.load_state_dict(state["model"])
        print(f"initialised from {cfg.init_from} (epoch {state.get('epoch')}, val {state.get('val')})")
    model = model.to(device)
    opt = build_optimizer(model, cfg)
    steps_per_epoch = math.ceil(len(train_loader) / cfg.grad_accum_steps)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lr_lambda(cfg, steps_per_epoch))
    use_amp = cfg.amp and device.type == "cuda"
    scaler = torch.amp.GradScaler("cuda", enabled=use_amp)

    norm_stats = NormStats(model)

    history, best, bad_epochs = [], -1.0, 0
    for epoch in range(1, cfg.epochs + 1):
        freeze = epoch <= cfg.freeze_backbone_epochs
        for p in model.backbone_parameters():
            p.requires_grad = not freeze
        model.train()
        t0, running, n, skipped, pending = time.time(), 0.0, 0, 0, False
        opt.zero_grad(set_to_none=True)
        for step, (x, y) in enumerate(train_loader, 1):
            x = x.to(device, non_blocking=True)
            y = {k: v.to(device, non_blocking=True) for k, v in y.items()}
            with torch.autocast(device.type, enabled=use_amp):
                out = model(x)
                loss, _ = multitask_loss(out, y, cfg)
            value = float(loss.detach())
            if norm_stats.keep_or_restore() and math.isfinite(value):
                scaler.scale(loss / cfg.grad_accum_steps).backward()
                running += value * len(x)
                n += len(x)
                pending = True
            else:
                skipped += 1
                print(f"  epoch {epoch} step {step}: skipped a batch that overflowed", flush=True)
                if skipped > max(10, len(train_loader) // 20):
                    raise RuntimeError("too many batches overflowed; try --set amp=false")
            if step % cfg.grad_accum_steps == 0 or step == len(train_loader):
                if pending:
                    scaler.unscale_(opt)
                    torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
                    scaler.step(opt)
                    scaler.update()
                    opt.zero_grad(set_to_none=True)
                    pending = False
                sched.step()
            if step % 50 == 0:
                print(f"  epoch {epoch} step {step}/{len(train_loader)} loss {running / max(n, 1):.4f}", flush=True)

        raw = predict(model, val_loader, device)
        vm = val_metrics(val_df, raw)
        row = {"epoch": epoch, "train_loss": running / max(n, 1), "seconds": round(time.time() - t0), **vm}
        history.append(row)
        pd.DataFrame(history).to_csv(out_dir / "history.csv", index=False)
        print(json.dumps(row))

        ckpt = {"model": model.state_dict(), "config": cfg.to_dict(), "epoch": epoch, "val": vm}
        torch.save(ckpt, out_dir / "last.pt")
        if vm["score"] > best:
            best, bad_epochs = vm["score"], 0
            torch.save(ckpt, out_dir / "best.pt")
            print(f"  new best score {best:.4f}")
        else:
            bad_epochs += 1
            if bad_epochs >= cfg.early_stop_patience:
                print(f"early stop: no improvement for {bad_epochs} epochs")
                break
    print(f"done; best val score {best:.4f}; checkpoint {out_dir / 'best.pt'}")
    return out_dir / "best.pt"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", type=str, default=None)
    ap.add_argument("--set", nargs="*", default=[], metavar="KEY=VALUE", help="override config values")
    args = ap.parse_args()
    cfg = load_config(args.config, args.set)
    if os.name == "nt" and cfg.num_workers > 0:
        # Windows spawns worker processes; keep it simple and robust on laptops.
        cfg.num_workers = 0
    train(cfg)


if __name__ == "__main__":
    main()
