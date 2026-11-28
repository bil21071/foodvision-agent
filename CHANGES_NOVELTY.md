
## Adaptive shelf-life fusion, dataset v2 and YOLO26 (15 Nov 2026)

| File | What changed | Why |
| --- | --- | --- |
| `research/adaptive_fusion.py` (new) | Per-item visual uncertainty (classifier confidence + disagreement between the head and the rule), split-conformal 90 % intervals per avocado, use-first ranking by the interval's lower bound | The novelty. Fixed fusion, Eq. (1), had MAE 2.72 days, worse than the learned head alone (2.26). Research-only: not used by the live app until it beats Eq. (1) on the test avocados. |
| `evaluation/eval_adaptive_shelf_life.py` (new) | Train → prior; validation avocados split into a tuning half and a calibration half; test scored once. Writes `results/adaptive_research/` | Leakage-free evaluation of the novelty. Needs `data/rsl.csv` and the avocado photos (run it on Colab, Part D of the new notebook). |
| `tests/test_adaptive_fusion.py` (new) | 6 unit tests | `python -m unittest tests.test_adaptive_fusion` |
| `agents/graph.py` | `eligible_food()`: spoiled or past-date items are never used in recipes and are listed as "check before eating"; a plan that still fails the checks after 3 tries is not shown (fail closed) | The old code showed a failed plan with only a warning. |
| `evaluation/eval_plans.py` | All systems are scored against eligible food only; new `no_plan_pct` | Same safety rules for every baseline. Re-run it and update the plan table in the paper. |
| `web/server.py`, `utils/voice.py`, `perception/live.py` | Use-today counts eligible food only; inventory rows carry `eligible`; report adds `check_first`; voice says "Check it before eating" and explains when no recipe is recommended | Follows the guardrail change. |
| `perception/train_detector.py` | New `--name`, `--dataset`, `--set_default`; writes `results/detector_<name>.json` and `weights/detector_<name>.pt`; no longer overwrites `weights/detector.pt` unless `--set_default` | Train v1/v2 and YOLOv8/YOLO26 side by side without overwriting each other. |
| `evaluation/compare_detectors.py` (new) | Table, per-class deltas and chart for all detector runs on the same test set | `python -m evaluation.compare_detectors --runs yolov8s yolov8s_v2 yolo26s_v2` |
| `notebooks/FoodVision_v2_YOLO26_Colab.ipynb` (new) | Colab: v2 dataset → YOLOv8s v2 → YOLO26s v2 (→ YOLO26n v2) → comparison → adaptive-fusion evaluation | Runs every new experiment in one place. |
| `config.py` | `RSL_MAE` uses the exact validation value; the Live page lists the v2 / YOLO26 detectors once their weights exist | |
| `web/frontend`, `web/dist` | Detector switch shows short labels (v8s, v8n, v8s v2, 26s v2, 26n v2) | Fits more than two detectors. |
| `presentation/FoodVision-Agent_Presentation.pptx` (new) | 17-slide deck with speaker notes | For the talk and the recorded video. |

Note: dataset v2 adds 73 own-fridge photos to **train only**; valid/test are identical to v1, so v1 vs v2 is a
controlled comparison, but there is still no test set from your own fridge. Label 20–30 new own photos for that.
