"""Build one manifest CSV that covers every dataset with harmonised labels.

Columns
  dataset, image_id, patient_id, eye, split, role, path (relative to the raw root),
  dr_grade (ICDR 0-4), referable (grade >= 2), vtdr (grade >= 3),
  dme (IDRiD risk of macular edema 0-2, else empty),
  quality (DeepDRiD 0/1 overall quality; DDR 0 = ungradable, 1 = gradable), clarity, field_def, artifact (DeepDRiD)

role says how the plan uses each image:
  train / val      -> model development (APTOS + DeepDRiD train/val, IDRiD train)
  test_internal    -> held-out patients/images from the training sources (APTOS test, IDRiD test, DeepDRiD eval)
  test_external    -> a source never seen in training (Messidor-2, French hospitals, different camera)
"""
import argparse
from pathlib import Path

import pandas as pd


def aptos(root: Path) -> pd.DataFrame:
    parts = []
    for csv, folder, split, role in [
        ("train_1.csv", "train_images/train_images", "train", "train"),
        ("valid.csv", "val_images/val_images", "val", "val"),
        ("test.csv", "test_images/test_images", "test", "test_internal"),
    ]:
        df = pd.read_csv(root / "aptos" / csv)
        parts.append(pd.DataFrame({
            "dataset": "aptos2019", "image_id": df.id_code, "patient_id": pd.NA, "eye": pd.NA,
            "split": split, "role": role, "path": "aptos/" + folder + "/" + df.id_code + ".png",
            "dr_grade": df.diagnosis}))
    return pd.concat(parts)


def idrid(root: Path) -> pd.DataFrame:
    base = root / "idrid" / "B. Disease Grading"
    parts = []
    for csv, folder, split, role in [
        ("a. IDRiD_Disease Grading_Training Labels.csv", "a. Training Set", "train", "train"),
        ("b. IDRiD_Disease Grading_Testing Labels.csv", "b. Testing Set", "test", "test_internal"),
    ]:
        df = pd.read_csv(base / "2. Groundtruths" / csv).iloc[:, :3]
        df.columns = ["image_id", "dr_grade", "dme"]
        parts.append(pd.DataFrame({
            "dataset": "idrid", "image_id": df.image_id, "patient_id": pd.NA, "eye": pd.NA,
            "split": split, "role": role,
            "path": f"idrid/B. Disease Grading/1. Original Images/{folder}/" + df.image_id + ".jpg",
            "dr_grade": df.dr_grade, "dme": df.dme}))
    return pd.concat(parts)


def messidor2(root: Path) -> pd.DataFrame:
    df = pd.read_csv(root / "messidor2" / "labels.csv")
    return pd.DataFrame({
        "dataset": "messidor2", "image_id": df.image_id, "patient_id": pd.NA, "eye": pd.NA,
        "split": "all", "role": "test_external", "path": "messidor2/" + df.file, "dr_grade": df.dr_grade})


def deepdrid(root: Path) -> pd.DataFrame:
    base = root / "deepdrid" / "regular_fundus_images"
    parts = []
    for name, split, role in [("regular-fundus-training", "train", "train"),
                              ("regular-fundus-validation", "val", "val")]:
        df = pd.read_csv(base / name / f"{name}.csv")
        grade = df.left_eye_DR_Level.fillna(df.right_eye_DR_Level).astype(int)
        parts.append(pd.DataFrame({
            "dataset": "deepdrid", "image_id": df.image_id, "patient_id": df.patient_id.astype(str),
            "eye": df.image_id.str.split("_").str[1].str[0].map({"l": "L", "r": "R"}),
            "split": split, "role": role,
            "path": f"deepdrid/regular_fundus_images/{name}/Images/" + df.patient_id.astype(str) + "/" + df.image_id + ".jpg",
            "dr_grade": grade, "quality": df["Overall quality"], "clarity": df.Clarity,
            "field_def": df["Field definition"], "artifact": df.Artifact}))
    ev = base / "Online-Challenge1&2-Evaluation"
    g = pd.read_excel(ev / "Challenge1_labels.xlsx")
    q = pd.read_excel(ev / "Challenge2_labels.xlsx")
    df = g.merge(q, on="image_id")
    pid = df.image_id.str.split("_").str[0]
    parts.append(pd.DataFrame({
        "dataset": "deepdrid", "image_id": df.image_id, "patient_id": pid,
        "eye": df.image_id.str.split("_").str[1].str[0].map({"l": "L", "r": "R"}),
        "split": "test", "role": "test_internal",
        "path": "deepdrid/regular_fundus_images/Online-Challenge1&2-Evaluation/Images/" + pid + "/" + df.image_id + ".jpg",
        "dr_grade": df.DR_Levels, "quality": df["Overall quality"], "clarity": df.Clarity,
        "field_def": df["Field definition"], "artifact": df.Artifact}))
    return pd.concat(parts)


def ddr(root: Path) -> pd.DataFrame:
    """DDR (13,673 images, 147 hospitals in China). Grade 5 = ungradable photo."""
    base = root / "ddr" / "DR_grading"
    parts = []
    for split, role in [("train", "train"), ("valid", "val"), ("test", "test_internal")]:
        df = pd.read_csv(base / f"{split}.txt", sep=" ", header=None, names=["file", "grade"])
        gradable = df.grade < 5
        parts.append(pd.DataFrame({
            "dataset": "ddr", "image_id": df.file.str.rsplit(".", n=1).str[0], "patient_id": pd.NA, "eye": pd.NA,
            "split": "val" if split == "valid" else split, "role": role,
            "path": f"ddr/DR_grading/{split}/" + df.file,
            # ungradable images keep no DR grade but are labelled as poor quality for the quality head
            "dr_grade": df.grade.where(gradable), "quality": gradable.astype(int)}))
    return pd.concat(parts)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", type=Path, default=Path("data/raw"))
    ap.add_argument("--out", type=Path, default=Path("data/manifest.csv"))
    args = ap.parse_args()

    m = pd.concat([aptos(args.raw), idrid(args.raw), messidor2(args.raw), deepdrid(args.raw), ddr(args.raw)],
                  ignore_index=True)
    m["dr_grade"] = m.dr_grade.astype("Int64")  # empty for ungradable DDR images
    graded = m.dr_grade.notna()
    m["referable"] = ((m.dr_grade >= 2) | (m.dme.fillna(0) >= 1)).astype("Int64").where(graded)
    m["vtdr"] = ((m.dr_grade >= 3) | (m.dme.fillna(0) >= 2)).astype("Int64").where(graded)
    missing = [p for p in m.path if not (args.raw / p).exists()]
    if missing:
        raise SystemExit(f"{len(missing)} images listed but not found, e.g. {missing[:3]}")
    args.out.parent.mkdir(parents=True, exist_ok=True)
    m.to_csv(args.out, index=False)
    print(m.groupby(["dataset", "role"]).size().to_string())
    print("\nDR grade counts by dataset:\n", pd.crosstab(m.dataset, m.dr_grade, margins=True).to_string())


if __name__ == "__main__":
    main()
