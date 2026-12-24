"""Clinical metrics: kappa for the grade, sensitivity/specificity at fixed operating points,
calibration error, and bootstrap confidence intervals."""
from __future__ import annotations

import numpy as np
from scipy.stats import beta
from sklearn.metrics import cohen_kappa_score, f1_score, roc_auc_score, confusion_matrix


def qwk(y_true, y_pred) -> float:
    return float(cohen_kappa_score(y_true, y_pred, weights="quadratic"))


def safe_auc(y_true, score) -> float:
    y_true = np.asarray(y_true)
    if len(np.unique(y_true)) < 2:
        return float("nan")
    return float(roc_auc_score(y_true, score))


def sens_spec(y_true, score, threshold: float) -> tuple[float, float]:
    y_true = np.asarray(y_true).astype(bool)
    pred = np.asarray(score) >= threshold
    sens = (pred & y_true).sum() / max(y_true.sum(), 1)
    spec = (~pred & ~y_true).sum() / max((~y_true).sum(), 1)
    return float(sens), float(spec)


def threshold_for_sensitivity(y_true, score, target: float) -> float:
    """Highest threshold that still reaches the target sensitivity (chosen on validation data only)."""
    y_true = np.asarray(y_true).astype(bool)
    pos = np.sort(np.asarray(score)[y_true])
    if len(pos) == 0:
        return 0.5
    k = int(np.floor((1 - target) * len(pos)))
    return float(pos[min(k, len(pos) - 1)])


def threshold_for_specificity(y_true, score, target: float) -> float:
    y_true = np.asarray(y_true).astype(bool)
    neg = np.sort(np.asarray(score)[~y_true])
    if len(neg) == 0:
        return 0.5
    k = int(np.ceil(target * len(neg))) - 1
    return float(np.nextafter(neg[min(max(k, 0), len(neg) - 1)], np.inf))


def upper_bound(misses: int, n: int, confidence: float = 0.95) -> float:
    """One-sided Clopper-Pearson upper limit: the true rate is below this with the given confidence."""
    return 1.0 if misses >= n else float(beta.ppf(confidence, misses + 1, n - misses))


def confident_normal_cutoff(y_true, score, source, max_missed: float = 0.02) -> float:
    """Highest cutoff where photos scoring below it are safe to batch-sign as normal (validation data only).

    Safe means that referable cases make up at most `max_missed` of them: overall even at the pessimistic
    end of the 95% interval, and also within every photo source, so an easy source full of healthy eyes
    cannot hide misses in a harder one. Returns 0 (batch-sign nothing) when no cutoff qualifies."""
    y, p, src = np.asarray(y_true).astype(bool), np.asarray(score), np.asarray(source)
    order = np.argsort(p)
    n = np.arange(1, len(p) + 1)
    missed = np.cumsum(y[order])
    ok = np.array([upper_bound(k, i) <= max_missed for k, i in zip(missed, n)])
    for s in np.unique(src):
        mine = src[order] == s
        n_s, missed_s = np.cumsum(mine), np.cumsum(mine & y[order])
        ok &= missed_s <= np.maximum(max_missed * n_s, 1)  # one miss in a small group proves nothing
    if not ok.any():
        return 0.0
    last = int(np.flatnonzero(ok)[-1])
    return float(p[order][last + 1]) if last + 1 < len(p) else 1.0


def expected_calibration_error(y_true, prob, n_bins: int = 15) -> float:
    y_true = np.asarray(y_true).astype(float)
    prob = np.asarray(prob)
    bins = np.linspace(0, 1, n_bins + 1)
    ece = 0.0
    for lo, hi in zip(bins[:-1], bins[1:]):
        m = (prob > lo) & (prob <= hi)
        if m.any():
            ece += m.mean() * abs(y_true[m].mean() - prob[m].mean())
    return float(ece)


def bootstrap_ci(fn, *arrays, n: int = 1000, seed: int = 0, alpha: float = 0.05) -> tuple[float, float]:
    rng = np.random.default_rng(seed)
    arrays = [np.asarray(a) for a in arrays]
    size = len(arrays[0])
    stats = []
    for _ in range(n):
        idx = rng.integers(0, size, size)
        try:
            v = fn(*(a[idx] for a in arrays))
        except ValueError:
            continue
        if not np.isnan(v):
            stats.append(v)
    if not stats:
        return float("nan"), float("nan")
    return float(np.quantile(stats, alpha / 2)), float(np.quantile(stats, 1 - alpha / 2))


def grade_report(y_true, y_pred) -> dict:
    return {
        "qwk": qwk(y_true, y_pred),
        "accuracy": float(np.mean(np.asarray(y_true) == np.asarray(y_pred))),
        "macro_f1": float(f1_score(y_true, y_pred, average="macro", labels=list(range(5)), zero_division=0)),
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=list(range(5))).tolist(),
    }
