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
cases always go to a doctor. Photos below the band are "confident normals" that can be signed as a batch, so its lower
end is set to keep missed referable cases under 2% of them, in every photo source; if no cutoff achieves that on
validation data, it is 0 and nothing is batch-signed. The 2% is worked out for a clinic where 20% of patients need
referral, not for our validation photos, where 45% do. Published screening studies report 15.3% (PMC12936284) and
19.4% (PMC6550188, without the patients enrolled for being high-risk); change it with `--prevalence`. Only then does it score the test sets, per dataset with bootstrap 95% intervals.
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

### Train / validation / test split

DDR's official split has a trap. Its photos come from two sources: `007-...` files, and files named by date. In the
official train and validation sets every date-named photo is healthy (2,511 of 2,511), and the date-named photos with
disease appear only in the test set. A model trained on that split can use the look of the photo instead of the
retina: the first run scored 0.964 referable AUC on DDR validation and 0.883 on DDR test.

`splits/balanced_v2.csv` (built by `scripts/resplit.py`, applied by default through `split_file`) deals DDR out again
50/20/30 with the same mix of source and grade in each part, keeps photos from the same day together, and removes 86
photos that appeared in two splits. Because of this, DDR results here are not comparable with papers that use the
official split; set `split_file=""` to reproduce those. Metrics are also reported per DDR source (`by_source`).
One limit remains: most date-named photos with disease were taken in May and June 2017 and most healthy ones earlier,
so Messidor-2 stays the fairest test.

Sources to cite: APTOS 2019 Blindness Detection (Kaggle); Li et al., DDR, Information Sciences 2019; Liu et al.,
DeepDRiD, Patterns 2022; Porwal et al., IDRiD, Data 2018; Decencière et al. and Abràmoff et al., Messidor-2.
