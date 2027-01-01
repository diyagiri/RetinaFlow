"""Evaluate a checkpoint the way a screening program would judge it.

    python -m retinaflow_ml.evaluate --checkpoint runs/colab/best.pt

Steps (all choices are made on validation data, then frozen):
  1. Predict every val / test image with flip test-time augmentation.
  2. Fit a temperature on val for the referable head (calibration).
  3. Pick two operating points on val: high sensitivity (screening) and high specificity.
  4. Pick an uncertainty band on val: AI results inside it are sent to a human. Its lower end keeps missed
     referable cases among 'confident normals' under 2%, in every photo source, for a clinic where
     20% of patients need referral (--prevalence).
  5. Report metrics per dataset with 95% bootstrap intervals. Messidor-2 is the external test.

Writes predictions.csv, metrics.json and operating_points.json next to the checkpoint.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd
import torch

from .config import Config
from .data import FundusDataset, build_transforms, load_manifest, select
from .metrics import (SCREENING_PREVALENCE, bootstrap_ci, confident_normal_cutoff, expected_calibration_error,
                      grade_report, missed_share, qwk, safe_auc,
                      sens_spec, threshold_for_sensitivity, threshold_for_specificity)
from .model import RetinaModel, coral_to_grade, coral_to_probs
from .train import make_loader, pick_device, predict


def load_checkpoint(path: Path, device: torch.device) -> tuple[RetinaModel, Config]:
    ckpt = torch.load(path, map_location="cpu", weights_only=False)
    cfg = Config(**ckpt["config"])
    cfg.split_file = ckpt["config"].get("split_file", "")  # runs from before the resplit used the official splits
    cfg.pretrained = False  # weights come from the checkpoint
    model = RetinaModel(cfg)
    model.load_state_dict(ckpt["model"])
    return model.to(device).eval(), cfg


def fit_temperature(logits: np.ndarray, y: np.ndarray) -> float:
    t = torch.ones(1, requires_grad=True)
    x = torch.as_tensor(logits, dtype=torch.float32)
    target = torch.as_tensor(y, dtype=torch.float32)
    opt = torch.optim.LBFGS([t], lr=0.1, max_iter=100)

    def closure():
        opt.zero_grad()
        loss = torch.nn.functional.binary_cross_entropy_with_logits(x / t.clamp_min(0.05), target)
        loss.backward()
        return loss
    opt.step(closure)
    return float(t.detach().clamp_min(0.05))


def sigmoid(x):
    return 1 / (1 + np.exp(-x))


def uncertainty_band(y: np.ndarray, p: np.ndarray, source: np.ndarray, max_error: float = 0.02,
                     prevalence: float = SCREENING_PREVALENCE) -> tuple[float, float]:
    """Results between lo and hi always go to a doctor's full read. The two ends are chosen separately,
    because a missed patient (below lo) costs far more than a false alarm (above hi)."""
    lo = confident_normal_cutoff(y, p, source, max_error, prevalence)
    order = np.argsort(-p)
    false_alarms = np.cumsum(~y[order].astype(bool)) / np.arange(1, len(p) + 1)
    ok = np.flatnonzero(false_alarms <= max_error)
    hi = float(np.nextafter(p[order][ok[-1]], 0)) if len(ok) else 1.0
    return lo, max(hi, lo)


def summarise(df: pd.DataFrame, ops: dict) -> dict:
    res: dict = {"n_images": int(len(df))}
    g = df[df.grade >= 0]
    if len(g):
        res["grade"] = grade_report(g.grade, g.pred_grade)
        res["grade"]["qwk_ci95"] = bootstrap_ci(qwk, g.grade.to_numpy(), g.pred_grade.to_numpy(), n=500)
    r = df[df.referable >= 0]
    if len(r) and r.referable.nunique() == 2:
        y, p = r.referable.to_numpy(), r.p_referable.to_numpy()
        res["referable"] = {"auc": safe_auc(y, p), "auc_ci95": bootstrap_ci(safe_auc, y, p, n=500),
                            "ece": expected_calibration_error(y, p), "prevalence": float(y.mean())}
        for name in ("high_sensitivity", "high_specificity"):
            se, sp = sens_spec(y, p, ops[name])
            res["referable"][name] = {"threshold": ops[name], "sensitivity": se, "specificity": sp}
        lo, hi = ops["uncertain_band"]
        confident = (p < lo) | (p > hi)
        res["referable"]["share_sent_to_human"] = float(1 - confident.mean())
        normal = p < lo
        res["referable"]["missed_referable_among_confident_normal"] = (
            float(y[normal].mean()) if normal.any() else 0.0)
        res["referable"]["share_confident_normal"] = float(normal.mean())
        # the same two numbers for a clinic with the assumed share of referable patients
        prev, a, b = ops["screening_prevalence"], normal[y == 1].mean(), normal[y == 0].mean()
        res["referable"]["at_screening_prevalence"] = {
            "prevalence": prev, "share_confident_normal": float(prev * a + (1 - prev) * b),
            "missed_referable_among_confident_normal": float(missed_share(a, b, prev))}
    q = df[df.quality >= 0]
    if len(q) and q.quality.nunique() == 2:
        res["quality_auc"] = safe_auc(q.quality, q.p_quality)
    d = df[df.dme >= 0]
    if len(d):
        res["dme_accuracy"] = float((d.dme == d.pred_dme).mean())
    return res


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--checkpoint", type=Path, required=True)
    ap.add_argument("--data-root", type=str, default=None, help="override the data folder used in training")
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--prevalence", type=float, default=SCREENING_PREVALENCE,
                    help="share of screened patients who need referral, for the batch sign-off cutoff")
    ap.add_argument("--max-images", type=int, default=0)
    args = ap.parse_args()

    device = pick_device("auto")
    model, cfg = load_checkpoint(args.checkpoint, device)
    if args.data_root:
        cfg.data_root, cfg.manifest = args.data_root, ""
    m = load_manifest(cfg.manifest_path, cfg.split_file)
    df = select(m, ["val", "test_internal", "test_external"], None, args.max_images, cfg.seed)
    ds = FundusDataset(df, Path(cfg.data_root), build_transforms(cfg.image_size, False, cfg.ben_graham))
    raw = predict(model, make_loader(ds, args.batch_size, 0 if device.type == "cpu" else 2), device,
                  amp=True, tta=True)

    val = (df.role == "val").to_numpy() & (df.referable >= 0).to_numpy()
    temperature = fit_temperature(raw["referable"][val], df.referable.to_numpy()[val]) if val.any() else 1.0
    probs = coral_to_probs(torch.from_numpy(raw["grade"])).numpy()
    df = df.assign(
        pred_grade=coral_to_grade(torch.from_numpy(raw["grade"])).numpy(),
        p_referable=sigmoid(raw["referable"] / temperature),
        p_quality=sigmoid(raw["quality"]),
        pred_dme=raw["dme"].argmax(1),
        **{f"p_grade{k}": probs[:, k] for k in range(5)},
    )

    yv, pv = df.referable.to_numpy()[val], df.p_referable.to_numpy()[val]
    ops = {
        "temperature": temperature,
        "high_sensitivity": threshold_for_sensitivity(yv, pv, 0.95),
        "high_specificity": threshold_for_specificity(yv, pv, 0.95),
        "uncertain_band": uncertainty_band(yv, pv, df.source.to_numpy()[val],
                                           prevalence=args.prevalence),
        "screening_prevalence": args.prevalence,
    }
    q = (df.role == "val").to_numpy() & (df.quality >= 0).to_numpy()
    # below this p(gradable) the app asks for a retake; set to catch 80% of ungradable val photos
    bad = df.p_quality.to_numpy()[q][df.quality.to_numpy()[q] == 0]
    ops["quality_threshold"] = float(np.quantile(bad, 0.80)) if len(bad) else 0.5

    report = {"operating_points": ops, "by_split": {}, "by_source": {}}
    for (role, dataset), part in df.groupby(["role", "dataset"]):
        report["by_split"][f"{role}/{dataset}"] = summarise(part, ops)
        print(f"{role}/{dataset}: " + json.dumps(
            {k: v for k, v in report["by_split"][f"{role}/{dataset}"].items() if k != "grade"}, default=str)[:300])

    for (role, source), part in df[df.dataset == "ddr"].groupby(["role", "source"]):
        report["by_source"][f"{role}/{source}"] = summarise(part, ops)

    out = args.checkpoint.parent
    df.to_csv(out / "predictions.csv", index=False)
    (out / "metrics.json").write_text(json.dumps(report, indent=2))
    (out / "operating_points.json").write_text(json.dumps(ops, indent=2))
    print(f"wrote {out / 'metrics.json'}")


if __name__ == "__main__":
    main()
