"""Multi-task retina model: one backbone, four clinical heads.

  grade      CORAL ordinal head: 4 logits for P(grade > k), k = 0..3. Respects that grade 3 is
             "between" 2 and 4, which plain softmax ignores.
  referable  1 logit, the decision a screening clinic acts on.
  quality    1 logit, gradable vs ungradable (drives the "retake photo" prompt).
  dme        3 logits, IDRiD macular edema risk 0-2.

forward() can also return the last feature map so the app can draw a class activation map (CAM)
for the referable head without needing gradients (works in ONNX on CPU).
"""
from __future__ import annotations

import torch
import torch.nn as nn
import torch.nn.functional as F

NUM_GRADES = 5


class CoralHead(nn.Module):
    """Shared weight vector, one bias per threshold (Cao et al., 2020)."""

    def __init__(self, in_features: int, num_classes: int = NUM_GRADES):
        super().__init__()
        self.fc = nn.Linear(in_features, 1, bias=False)
        self.bias = nn.Parameter(torch.zeros(num_classes - 1))

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return self.fc(x) + self.bias


def _load_retfound(cfg) -> nn.Module:
    """RETFound (Zhou et al., Nature 2023): ViT-Large pretrained on 1.6M retinal photos.
    The weights on Hugging Face are gated: accept the terms on the model page and log in with
    `huggingface-cli login` (or set HF_TOKEN) first."""
    import timm
    from huggingface_hub import hf_hub_download

    model = timm.create_model("vit_large_patch16_224", pretrained=False, num_classes=0,
                              global_pool="", img_size=cfg.image_size, drop_path_rate=0.2)
    ckpt = torch.load(hf_hub_download(cfg.retfound_repo, cfg.retfound_file), map_location="cpu",
                      weights_only=False)
    state = ckpt.get("model", ckpt)
    state = {k: v for k, v in state.items() if not k.startswith(("head", "decoder", "mask_token"))}
    if "pos_embed" in state and state["pos_embed"].shape != model.pos_embed.shape:
        from timm.layers import resample_abs_pos_embed
        grid = cfg.image_size // 16
        state["pos_embed"] = resample_abs_pos_embed(state["pos_embed"], (grid, grid), num_prefix_tokens=1)
    missing, unexpected = model.load_state_dict(state, strict=False)
    print(f"RETFound loaded; missing={len(missing)} unexpected={len(unexpected)}")
    return model


class RetinaModel(nn.Module):
    def __init__(self, cfg):
        super().__init__()
        import timm

        if cfg.backbone == "retfound":
            self.backbone = _load_retfound(cfg)
        else:
            self.backbone = timm.create_model(cfg.backbone, pretrained=cfg.pretrained, num_classes=0,
                                              global_pool="")
        d = self.backbone.num_features
        self.is_vit = cfg.backbone == "retfound" or "vit" in cfg.backbone
        self.dropout = nn.Dropout(cfg.drop_rate)
        self.grade = CoralHead(d)
        self.referable = nn.Linear(d, 1)
        self.quality = nn.Linear(d, 1)
        self.dme = nn.Linear(d, 3)

    def feature_map(self, x: torch.Tensor) -> torch.Tensor:
        """Return features as (B, C, H, W) for both CNNs and ViTs."""
        f = self.backbone(x)
        if f.ndim == 3:  # ViT tokens (B, 1 + N, C): drop the class token, fold patches into a grid
            n_prefix = getattr(self.backbone, "num_prefix_tokens", 1)
            tokens = f[:, n_prefix:]
            side = int(tokens.shape[1] ** 0.5)
            f = tokens.transpose(1, 2).reshape(f.shape[0], -1, side, side)
        return f

    def forward(self, x: torch.Tensor, return_features: bool = False):
        fmap = self.feature_map(x)
        pooled = self.dropout(fmap.mean(dim=(2, 3)))
        out = {
            "grade": self.grade(pooled),
            "referable": self.referable(pooled).squeeze(1),
            "quality": self.quality(pooled).squeeze(1),
            "dme": self.dme(pooled),
        }
        if return_features:
            out["features"] = fmap
        return out

    def backbone_parameters(self):
        return self.backbone.parameters()

    def head_parameters(self):
        for m in (self.grade, self.referable, self.quality, self.dme):
            yield from m.parameters()


def coral_to_probs(logits: torch.Tensor) -> torch.Tensor:
    """Cumulative P(grade > k) -> per-grade probabilities (B, 5), kept monotone and normalised."""
    p_gt = torch.sigmoid(logits)
    p_gt = torch.cummin(p_gt, dim=1).values  # enforce P(>0) >= P(>1) >= ...
    ones = torch.ones_like(p_gt[:, :1])
    zeros = torch.zeros_like(p_gt[:, :1])
    upper = torch.cat([ones, p_gt], dim=1)
    lower = torch.cat([p_gt, zeros], dim=1)
    return (upper - lower).clamp_min(0)


def coral_to_grade(logits: torch.Tensor) -> torch.Tensor:
    return (torch.sigmoid(logits) > 0.5).sum(dim=1)


def multitask_loss(out: dict, y: dict, cfg) -> tuple[torch.Tensor, dict]:
    """Sum of per-head losses; each head only sees images that carry its label."""
    parts: dict[str, torch.Tensor] = {}
    g = y["grade"]
    m = g >= 0
    if m.any():
        levels = torch.arange(NUM_GRADES - 1, device=g.device)
        target = (g[m].unsqueeze(1) > levels).float()
        parts["grade"] = F.binary_cross_entropy_with_logits(out["grade"][m], target)
    for key in ("referable", "quality"):
        t = y[key]
        m = t >= 0
        if m.any():
            parts[key] = F.binary_cross_entropy_with_logits(out[key][m], t[m].float())
    t = y["dme"]
    m = t >= 0
    if m.any():
        parts["dme"] = F.cross_entropy(out["dme"][m], t[m])
    weights = {"grade": cfg.w_grade, "referable": cfg.w_referable, "quality": cfg.w_quality, "dme": cfg.w_dme}
    total = sum(weights[k] * v for k, v in parts.items())
    return total, {k: float(v.detach()) for k, v in parts.items()}
