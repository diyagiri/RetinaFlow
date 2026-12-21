"""Export a trained checkpoint for the app: an ONNX file that runs on a laptop CPU, plus a model card.

    python -m retinaflow_ml.export_onnx --checkpoint runs/colab/best.pt --out ../backend/model

Writes:
  retinaflow.onnx   inputs: image (1, 3, S, S) normalised; outputs: grade, referable, quality, dme, features
  model_card.json   image size, normalisation, temperature, operating points, and the referable head's
                    weights so the app can draw a heatmap (CAM) from `features` without gradients.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import torch

from .data import IMAGENET_MEAN, IMAGENET_STD
from .evaluate import load_checkpoint


class ExportWrapper(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, image):
        out = self.model(image, return_features=True)
        return out["grade"], out["referable"], out["quality"], out["dme"], out["features"]


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--checkpoint", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=Path("../backend/model"))
    args = ap.parse_args()

    model, cfg = load_checkpoint(args.checkpoint, torch.device("cpu"))
    args.out.mkdir(parents=True, exist_ok=True)
    dummy = torch.zeros(1, 3, cfg.image_size, cfg.image_size)
    torch.onnx.export(
        ExportWrapper(model), (dummy,), str(args.out / "retinaflow.onnx"),
        input_names=["image"], output_names=["grade", "referable", "quality", "dme", "features"],
        dynamic_axes={"image": {0: "batch"}}, opset_version=17, dynamo=False,
    )

    ops_path = args.checkpoint.parent / "operating_points.json"
    ops = json.loads(ops_path.read_text()) if ops_path.exists() else {}
    metrics_path = args.checkpoint.parent / "metrics.json"
    card = {
        "name": f"RetinaFlow {cfg.backbone}",
        "backbone": cfg.backbone,
        "image_size": cfg.image_size,
        "ben_graham": cfg.ben_graham,
        "mean": IMAGENET_MEAN,
        "std": IMAGENET_STD,
        "temperature": ops.get("temperature", 1.0),
        "thresholds": {
            "referable_high_sensitivity": ops.get("high_sensitivity", 0.5),
            "referable_high_specificity": ops.get("high_specificity", 0.5),
            "uncertain_band": ops.get("uncertain_band", [0.2, 0.8]),
            "quality": ops.get("quality_threshold", 0.5),
        },
        "cam_weights": model.referable.weight.detach().squeeze(0).tolist(),
        "cam_bias": float(model.referable.bias.detach()),
        "trained_on": cfg.train_datasets,
        "metrics": json.loads(metrics_path.read_text())["by_split"] if metrics_path.exists() else {},
    }
    (args.out / "model_card.json").write_text(json.dumps(card))
    size_mb = (args.out / "retinaflow.onnx").stat().st_size / 1e6
    print(f"exported {args.out / 'retinaflow.onnx'} ({size_mb:.1f} MB) and model_card.json")


if __name__ == "__main__":
    main()
