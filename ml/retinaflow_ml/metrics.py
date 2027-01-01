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


# Share of screened patients who need referral. The datasets hold far more disease (45% of our validation photos),
# which would make any model look less safe than it is in a clinic. Published screening studies in routine care:
#   15.3% (54 of 353), hospital diabetes clinic, Brussels 2024, PMC12936284
#   19.4% (97 of 500), US primary care, PMC6550188, leaving out the patients enrolled for being high-risk
# We use the cautious end: a higher share means a stricter cutoff.
SCREENING_PREVALENCE = 0.20


def missed_share(miss_rate, clear_rate, prevalence: float):
    """Referable share among batch-signed patients, for a clinic where `prevalence` of patients are referable.
    miss_rate: part of all referable patients below the cutoff. clear_rate: part of all others below it."""
    missed = prevalence * np.asarray(miss_rate, dtype=float)
    signed = missed + (1 - prevalence) * np.asarray(clear_rate, dtype=float)
    return np.divide(missed, signed, out=np.zeros_like(signed), where=signed > 0)


def confident_normal_cutoff(y_true, score, source, max_missed: float = 0.02,
                            prevalence: float = SCREENING_PREVALENCE) -> float:
    """Highest cutoff where photos scoring below it are safe to batch-sign as normal (validation data only).

    Safe means that referable cases would make up at most `max_missed` of them in a clinic with the given
    prevalence: overall even at the pessimistic end of the 95% interval, and also within every photo source,
    so an easy source full of healthy eyes cannot hide misses in a harder one. Returns 0 (batch-sign nothing)
    when no cutoff qualifies."""
    y, p, src = np.asarray(y_true).astype(bool), np.asarray(score), np.asarray(source)
    order = np.argsort(p)
    y, src = y[order], src[order]
    if y.all() or not y.any():
        return 0.0  # safety cannot be measured without both kinds of patient
    worst = np.array([upper_bound(k, int(y.sum())) for k in np.cumsum(y)])
    ok = missed_share(worst, np.cumsum(~y) / (~y).sum(), prevalence) <= max_missed
    for s in np.unique(src):
        ref, other = (src == s) & y, (src == s) & ~y
        share = missed_share(np.cumsum(ref) / max(ref.sum(), 1), np.cumsum(other) / max(other.sum(), 1), prevalence)
        ok &= (share <= max_missed) | (np.cumsum(ref) <= 1)  # one miss in a small group proves nothing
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
