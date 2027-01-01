"""Clinic-day simulation: the business case in numbers.

Replays test-set photos as a stream of patients through two workflows:
  today        every photo read by a doctor in arrival order; results in days; recalls for bad photos
  RetinaFlow   quality check at capture, AI triage, urgent-first queue, batch sign-off of confident normals

Inputs
  --predictions  predictions.csv written by `python -m retinaflow_ml.evaluate` (real model output), or
  --manifest     the dataset manifest with --simulate-model, which fakes model scores from the labels
                 (for trying the script before a model is trained; every output is marked SIMULATED MODEL)

Every assumption is a command-line option with its source, so the numbers can be defended.

    python simulation/clinic_day.py --predictions runs/effb3_384/predictions.csv --out simulation/output
    python simulation/clinic_day.py --manifest data/processed_512/manifest.csv --simulate-model
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

ASSUMPTIONS = {
    "screening_prevalence": (0.20, "share of screened patients who need referral; 15.3% in PMC12936284, "
                                   "19.4% of the unselected patients in PMC6550188"),
    "minutes_per_full_read": (2.0, "typical two-field grading time per patient (prototype assumption)"),
    "minutes_per_batch_read": (0.25, "glance-and-confirm for AI confident normals (prototype assumption)"),
    "follow_up_slow_results": (0.12, "follow-up after human reading days later, PubMed 38026608"),
    "follow_up_same_day": (0.355, "follow-up with same-visit AI results, PubMed 38026608"),
}


def simulate_scores(m: pd.DataFrame, seed: int = 0) -> pd.DataFrame:
    """Fake but realistic model scores from the labels (AUC around 0.93), for dry runs only."""
    rng = np.random.default_rng(seed)
    df = m.copy()
    ref = df.referable.fillna(0).to_numpy()
    logit = np.where(ref == 1, 1.6, -1.6) + rng.normal(0, 1.2, len(df)) + 0.4 * df.dr_grade.fillna(0).to_numpy()
    df["p_referable"] = 1 / (1 + np.exp(-logit))
    q = df.quality.fillna(1).to_numpy()
    df["p_quality"] = 1 / (1 + np.exp(-(np.where(q == 1, 2.0, -1.5) + rng.normal(0, 1.0, len(df)))))
    df = df.rename(columns={"dr_grade": "grade"})
    df["grade"] = df.grade.fillna(-1)
    df["referable"] = df.referable.fillna(-1)
    df["quality"] = df.quality.fillna(-1)
    return df


def run(df: pd.DataFrame, ops: dict, a: dict) -> dict:
    lo = ops.get("uncertain_band", [0.15, 0.7])[0]
    t_sens = ops.get("high_sensitivity", 0.3)
    q_thr = ops.get("quality_threshold", 0.5)
    res: dict = {"n_patients": int(len(df))}

    # 1. recalls avoided: ungradable photos caught at capture instead of days later
    ung = df[df.quality == 0]
    if len(ung):
        caught = float((ung.p_quality < q_thr).mean())
        res["ungradable_photos"] = int(len(ung))
        res["ungradable_caught_at_capture"] = round(caught, 3)
        res["recall_visits_avoided_per_1000"] = round(1000 * len(ung) / len(df) * caught, 1)

    g = df[df.referable >= 0].copy()
    y = g.referable.to_numpy().astype(bool)
    p = g.p_referable.to_numpy()
    # The test photos hold far more disease than a screening clinic, so weight them back to a realistic mix.
    prev = a["screening_prevalence"] if 0 < y.mean() < 1 else float(y.mean())
    w = np.where(y, prev / max(y.mean(), 1e-9), (1 - prev) / max(1 - y.mean(), 1e-9))

    # 2. reading workload: confident normals are batch-signed
    normal = p < lo
    res["share_confident_normal"] = round(float(np.average(normal, weights=w)), 3)
    res["missed_referable_among_confident_normal"] = round(
        float(np.average(y[normal], weights=w[normal])) if normal.any() else 0.0, 4)
    full_today = 1000 * a["minutes_per_full_read"]
    batch = float(np.average(normal, weights=w))
    with_ai = 1000 * ((1 - batch) * a["minutes_per_full_read"] + batch * a["minutes_per_batch_read"])
    res["doctor_hours_per_1000_today"] = round(full_today / 60, 1)
    res["doctor_hours_per_1000_retinaflow"] = round(with_ai / 60, 1)
    res["doctor_hours_saved_per_1000"] = round((full_today - with_ai) / 60, 1)

    # 3. urgent-first queue: where do sight-threatening (grade >= 3) patients sit?
    vt = (g.grade.to_numpy() >= 3)
    if vt.any():
        order = np.argsort(-p)
        rank = np.empty(len(p))
        rank[order] = (np.cumsum(w[order]) - w[order]) / w.sum()  # 0 = top of the queue
        res["vtdr_median_queue_position_sorted"] = round(float(np.median(rank[vt])), 3)
        res["vtdr_median_queue_position_unsorted"] = 0.5
        res["vtdr_in_top_10pct_of_queue"] = round(float((rank[vt] <= 0.10).mean()), 3)

    # 4. patients reaching treatment, per 1000 screened (projection)
    sens = float((p[y] >= t_sens).mean()) if y.any() else float("nan")
    res["referable_prevalence"] = round(prev, 3)
    res["sensitivity_at_screening_threshold"] = round(sens, 3)
    today = 1000 * prev * a["follow_up_slow_results"]
    rf = 1000 * prev * sens * a["follow_up_same_day"]
    res["reach_clinic_per_1000_today"] = round(today, 1)
    res["reach_clinic_per_1000_retinaflow"] = round(rf, 1)
    res["north_star_multiplier"] = round(rf / today, 2) if today else None
    return res


def to_markdown(res: dict, a: dict, simulated: bool, by: dict) -> str:
    lines = ["# Clinic-day simulation", ""]
    if simulated:
        lines += ["**SIMULATED MODEL**: scores were generated from the labels, not by a trained model. "
                  "Re-run with --predictions after training.", ""]
    lines += ["| Measure | Today | RetinaFlow |", "|---|---|---|",
              f"| Referable patients reaching the eye clinic per 1,000 screened (projection) | {res['reach_clinic_per_1000_today']} | {res['reach_clinic_per_1000_retinaflow']} |",
              f"| Doctor hours per 1,000 patients | {res['doctor_hours_per_1000_today']} | {res['doctor_hours_per_1000_retinaflow']} |"]
    if "vtdr_median_queue_position_sorted" in res:
        lines.append(f"| Median queue position of sight-threatening cases (0 = first) | 0.50 | {res['vtdr_median_queue_position_sorted']} |")
    if "ungradable_caught_at_capture" in res:
        lines.append(f"| Ungradable photos caught while the patient is still there | 0% | {res['ungradable_caught_at_capture']:.0%} |")
    lines += ["", f"Confident normals batch-signed: {res['share_confident_normal']:.0%}; referable cases among them: "
              f"{res['missed_referable_among_confident_normal']:.2%} (limit used to set the cutoff on validation data: 2%).", "",
              "## Per dataset", "", "| Dataset | Patients | Confident normal | Missed among them | Sensitivity |", "|---|---|---|---|---|"]
    for name, r in by.items():
        lines.append(f"| {name} | {r['n_patients']} | {r['share_confident_normal']:.0%} | "
                     f"{r['missed_referable_among_confident_normal']:.2%} | {r['sensitivity_at_screening_threshold']:.3f} |")
    lines += ["", "## Assumptions", ""] + [f"- {k} = {v} ({ASSUMPTIONS[k][1]})" for k, v in a.items()]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--predictions", type=Path)
    ap.add_argument("--manifest", type=Path)
    ap.add_argument("--simulate-model", action="store_true")
    ap.add_argument("--operating-points", type=Path, help="defaults to operating_points.json next to predictions")
    ap.add_argument("--roles", default="test_internal,test_external")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "output")
    for k, (v, help_) in ASSUMPTIONS.items():
        ap.add_argument(f"--{k.replace('_', '-')}", type=float, default=v, help=help_)
    args = ap.parse_args()

    if args.predictions:
        df = pd.read_csv(args.predictions)
        ops_path = args.operating_points or args.predictions.parent / "operating_points.json"
        ops = json.loads(ops_path.read_text()) if ops_path.exists() else {}
        simulated = False
    elif args.manifest and args.simulate_model:
        df = simulate_scores(pd.read_csv(args.manifest))
        ops, simulated = {}, True
    else:
        ap.error("give --predictions, or --manifest with --simulate-model")
    df = df[df.role.isin(args.roles.split(","))]
    a = {k: getattr(args, k) for k in ASSUMPTIONS}

    res = run(df, ops, a)
    by = {name: run(part, ops, a) for name, part in df.groupby("dataset")}
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "summary.json").write_text(json.dumps({"overall": res, "by_dataset": by, "assumptions": a,
                                                       "simulated_model": simulated}, indent=2))
    md = to_markdown(res, a, simulated, by)
    (args.out / "summary.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
