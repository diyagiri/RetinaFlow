# AI engine

One backbone, four clinical heads, trained on five public datasets:

| Head | Output | Labels from |
|---|---|---|
| Grade | ICDR 0-4, ordinal (CORAL) | all datasets |
| Referable DR | grade 2+ or macular edema | all datasets |
| Quality | gradable vs ungradable | DeepDRiD quality, DDR ungradable photos |
| Macular edema | risk 0-2 | IDRiD |

Each head only learns from images that carry its label (masked multi-task loss). Training uses balanced sampling
so rare grades are seen often, heavy augmentation, mixed precision and early stopping on validation data.

`evaluate.py` then works like a screening program would: it fits a temperature on validation data (calibration),
picks a high-sensitivity screening threshold (95%) and a high-specificity threshold, and an uncertainty band whose
cases always go to a doctor. Only then does it score the test sets, per dataset with bootstrap 95% intervals.
Messidor-2 (French hospitals) is never used for training or tuning.

`export_onnx.py` writes `retinaflow.onnx` (runs on a laptop CPU) and `model_card.json` (thresholds, metrics, and
the referable head's weights so the app can draw class-activation heatmaps without gradients).

## Configs

| Config | Where | Notes |
|---|---|---|
| `colab_fast.yaml` | Colab T4 | EfficientNet-B0, 320 px, about 1 hour. Run first. |
| `colab_t4.yaml` | Colab T4 | EfficientNet-B3, 384 px. The model to show. |
| `retfound_colab.yaml` | Colab T4 | RETFound foundation model (gated weights: accept the terms on Hugging Face and set `HF_TOKEN`). |
| `baseline_resnet50_aptos.yaml` | Colab T4 | The original project (ResNet50, APTOS only) for the comparison table. |
| `kaggle_p100.yaml` | Kaggle | Backup if Colab GPU time runs out. |
| `cpu_smoke.yaml` | any laptop | 64 images, checks the code runs. |

Override any value on the command line: `python -m retinaflow_ml.train --config configs/colab_t4.yaml --set epochs=10 batch_size=16`.

## Data

`scripts/download_data.py`, `build_manifest.py` and `preprocess.py` rebuild the dataset from the original sources
(about 29 GB raw). `scripts/fix_idrid_test.py` repairs a naming clash in the first build, where IDRiD test images
had the same file names as train images; the fixed files ship as `dr_processed_512_part4_idrid_test_fix.zip`.
Until that patch is applied, the loader drops the affected rows and prints a warning.

Sources to cite: APTOS 2019 Blindness Detection (Kaggle); Li et al., DDR, Information Sciences 2019; Liu et al.,
DeepDRiD, Patterns 2022; Porwal et al., IDRiD, Data 2018; Decencière et al. and Abràmoff et al., Messidor-2.
