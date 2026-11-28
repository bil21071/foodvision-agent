"""Offline adaptive-fusion experiment for FoodVision-Agent.

Run FROM PROJECT ROOT:
  python -m evaluation.eval_adaptive_shelf_life --rsl_csv data/rsl.csv

Requires pretrained weights/freshness.pt and the *original avocado images* that
rsl.csv references. No detector/vision retraining, LLM, or Ollama is needed.

Data protocol: TRAIN specimens -> prior L. VAL specimens split into tuning vs
calibration (disjoint by specimen). Test specimens -> final held-out results.
No test outcome is used to choose params or conformal q.
"""
import argparse
import json
import math
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

import config
from research.adaptive_fusion import (FusionParams, adaptive_predict,
                                      conformity_quantile, interval, alert_use_first)


def predict_images(df, model, mean_life: float, cache: Path | None = None):
    """Predictions with specimen identity; cache keyed by file and model assumed unchanged."""
    if cache is not None and cache.is_file():
        d = pd.read_csv(cache)
        expected = {"path", "specimen", "split", "true_days", "rule_days", "visual_days", "confidence"}
        if expected <= set(d.columns) and len(d) == len(df) and list(d.path.astype(str)) == list(df.path.astype(str)):
            print(f"Reusing prediction cache: {cache}")
            return d
        print("Cache does not match current dataset; regenerating predictions")
    from perception.vision import FreshnessModel
    m = FreshnessModel(model)
    if not m.has_reg:
        raise RuntimeError("This freshness.pt has no days-left regression head")
    rows = []
    for i, r in enumerate(df.itertuples(index=False), 1):
        with Image.open(r.path) as im:
            probs, d = m(im.convert("RGB"))
        if d is None:
            raise RuntimeError(f"No days-left prediction for {r.path}")
        label = max(probs, key=probs.get)
        prior = max(0.0, mean_life - float(r.day))
        factor = config.FRESHNESS_LIFE_FACTOR.get(label, 1.0)
        rule = min(prior, mean_life * factor)
        rows.append({"path": str(r.path), "specimen": str(r.specimen), "split": str(r.split),
                     "true_days": float(r.days_left), "visual_days": float(d), "confidence": max(probs.values()),
                     "label": label, "prior_days": prior, "rule_days": rule})
        if i % 250 == 0:
            print(f"Predicted {i}/{len(df)} photos")
    out = pd.DataFrame(rows)
    if cache is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        out.to_csv(cache, index=False)
    return out


def mae(a, b):
    return float(np.mean(np.abs(np.asarray(a) - np.asarray(b))))


def predict_frame(frame, p):
    rows = [adaptive_predict(v, r, c, p) for v, r, c in zip(frame.visual_days,
                                                              frame.rule_days, frame.confidence)]
    return pd.DataFrame(rows, index=frame.index)


def split_groups(val: pd.DataFrame, seed: int):
    specs = sorted(val.specimen.astype(str).unique())
    if len(specs) < 10:
        raise ValueError("Need >=10 distinct validation specimens for reliable tuning/calibration split")
    rng = np.random.default_rng(seed)
    rng.shuffle(specs)
    n = len(specs) // 2
    tune = val[val.specimen.isin(specs[:n])].copy()
    calib = val[val.specimen.isin(specs[n:])].copy()
    assert set(tune.specimen).isdisjoint(set(calib.specimen))
    return tune, calib


def alerts(truth, lower, threshold):
    true_urgent = np.asarray(truth) <= threshold
    alarm = np.asarray(lower) <= threshold
    tp = int(np.sum(alarm & true_urgent))
    fp = int(np.sum(alarm & ~true_urgent))
    fn = int(np.sum(~alarm & true_urgent))
    return {"precision": round(tp / (tp + fp), 4) if tp + fp else None,
            "recall": round(tp / (tp + fn), 4) if tp + fn else None,
            "false_alarms": fp, "missed_urgent": fn}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--rsl_csv", required=True)
    ap.add_argument("--weights", default=str(config.FRESHNESS_WEIGHTS))
    ap.add_argument("--predictions_csv", default=None, help="Optional precomputed VAL+TEST predictions with specimen IDs")
    ap.add_argument("--out", default="results/adaptive_research")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--miscoverage", type=float, default=0.1)
    ap.add_argument("--urgent_days", type=float, default=1.0)
    ap.add_argument("--cache", action="store_true", help="Reuse previously generated per-photo model predictions")
    a = ap.parse_args()
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    df = pd.read_csv(a.rsl_csv)
    needed = {"path", "days_left", "day", "total_life", "specimen", "split"}
    if not needed <= set(df.columns):
        raise ValueError(f"rsl.csv missing {sorted(needed - set(df.columns))}")
    if not {"train", "val", "test"} <= set(df.split):
        raise ValueError("Need train, val and test splits in rsl.csv")
    group_splits = df.groupby("specimen").split.nunique()
    if int(group_splits.max()) > 1:
        raise ValueError("Leakage: some specimens appear in multiple splits")
    train = df[df.split == "train"]
    mean_life = float(train.groupby("specimen").total_life.first().mean())
    if not math.isfinite(mean_life) or mean_life <= 0:
        raise ValueError("Cannot infer training mean lifetime")
    if a.predictions_csv:
        preds = pd.read_csv(a.predictions_csv)
        required_preds = {"specimen", "split", "true_days", "visual_days", "rule_days", "confidence", "prior_days"}
        if not required_preds <= set(preds.columns):
            raise ValueError(f"Prediction CSV missing {sorted(required_preds - set(preds.columns))}")
        # Verify that heldout groups match dataset labels, preventing accidental test leakage.
        for split in ("val", "test"):
            actual = set(preds[preds.split == split].specimen.astype(str))
            expected = set(df[df.split == split].specimen.astype(str))
            if actual != expected:
                raise ValueError(f"Prediction CSV {split} specimen IDs do not match the source labels")
    else:
        missing = [p for p in df[df.split.isin(["val", "test"])].path if not Path(p).is_file()]
        if missing:
            raise FileNotFoundError(f"{len(missing)} image paths missing; first: {missing[0]}")
        used = df[df.split.isin(["val", "test"])].copy()
        cache_path = out / "image_predictions_cache.csv" if a.cache else None
        preds = predict_images(used, a.weights, mean_life, cache_path)
    val = preds[preds.split == "val"].copy()
    test = preds[preds.split == "test"].copy()
    tune, calibration = split_groups(val, a.seed)
    vis_mae = mae(tune.visual_days, tune.true_days)
    kb_sigma = max(0.25, float(config.KB_REL_SPREAD * mean_life))
    # Grid search ONLY on tuning specimens. Fused model is ALWAYS evaluated as a
    # method in its own right; it is not allowed to tune using test labels.
    best = None
    grid = [(kb, cs, ds) for kb in (0.5, 1.0, 2.0, 4.0, 8.0)
            for cs in (0.0, 1.0, 2.0, 4.0)
            for ds in (0.0, 1.0, 2.0, 4.0)]
    for kb_mult, conf_strength, disagreement_strength in grid:
        p = FusionParams(visual_mae=vis_mae, kb_sigma=kb_sigma, kb_multiplier=kb_mult,
                         confidence_strength=conf_strength, disagreement_strength=disagreement_strength,
                         scale_days=mean_life)
        pp = predict_frame(tune, p)
        err = mae(pp.days, tune.true_days)
        if best is None or err < best[0] - 1e-10:
            best = (err, p)
    tune_err, p = best
    cal_pred = predict_frame(calibration, p)
    scores = abs(calibration.true_days.to_numpy() - cal_pred.days.to_numpy()) / cal_pred.scale.to_numpy()
    # Max residual per specimen: covers a full specimen's sequence, not just one photo.
    group_scores = pd.DataFrame({"specimen": calibration.specimen.values, "score": scores}).groupby("specimen").score.max().to_dict()
    q = conformity_quantile(group_scores, a.miscoverage)
    if not math.isfinite(q):
        raise ValueError("Not enough calibration specimens to derive a finite group conformal interval")
    p = FusionParams(**{**p.to_dict(), "conformal_q": q})

    out_test = predict_frame(test, p)
    lower, upper = [], []
    for row in out_test.to_dict("records"):
        lo, hi = interval(row, q)
        lower.append(lo); upper.append(hi)
    # Reproduce ORIGINAL fixed inverse-variance fusion on this SAME test split,
    # using validation-split visual MAE (not test labels).
    fixed_w = kb_sigma ** 2 / (kb_sigma ** 2 + vis_mae ** 2)
    fixed = fixed_w * test.visual_days.to_numpy() + (1.0 - fixed_w) * test.rule_days.to_numpy()
    methods = {
        "prior": test.prior_days.to_numpy(),
        "freshness_rule": test.rule_days.to_numpy(),
        "learned": test.visual_days.to_numpy(),
        "fixed_fusion": fixed,
        "adaptive_fusion": out_test.days.to_numpy(),
    }
    method_metrics = {
        k: {"MAE_days": mae(yhat, test.true_days),
            "RMSE_days": float(np.sqrt(np.mean((yhat - test.true_days.to_numpy()) ** 2)))}
        for k, yhat in methods.items()
    }
    y = test.true_days.to_numpy()
    lower, upper = np.asarray(lower), np.asarray(upper)
    cover_by_photo = float(np.mean((y >= lower) & (y <= upper)))
    grouped_covered = (pd.DataFrame({"specimen": test.specimen.values,
                                      "covered": (y >= lower) & (y <= upper)})
                       .groupby("specimen").covered.all())
    summary = {
        "method_metrics": method_metrics,
        "tuning_mae_days": tune_err,
        "tune_specimens": int(tune.specimen.nunique()),
        "calibration_specimens": int(calibration.specimen.nunique()),
        "test_specimens": int(test.specimen.nunique()),
        "test_photos": int(len(test)),
        "nominal_coverage": 1 - a.miscoverage,
        "empirical_photo_coverage": cover_by_photo,
        "empirical_full_specimen_coverage": float(grouped_covered.mean()),
        "interval_mean_width_days": float(np.mean(upper - lower)),
        "alert_baseline": alerts(y, fixed, a.urgent_days),
        "alert_adaptive_lower_bound": alerts(y, lower, a.urgent_days),
        "note": "Results estimate dataset-defined ripening thresholds, not food safety."
    }
    output = test.copy()
    output["fixed_days"] = fixed
    output["adaptive_days"] = out_test.days.to_numpy()
    output["visual_weight"] = out_test.visual_weight.to_numpy()
    output["lower_days"] = lower
    output["upper_days"] = upper
    output["use_first_alert"] = lower <= a.urgent_days
    output.to_csv(out / "heldout_predictions.csv", index=False)
    (out / "adaptive_fusion_params.json").write_text(json.dumps(p.to_dict(), indent=2), encoding="utf-8")
    (out / "comparison.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=2))
    print(f"Saved to {out}")


if __name__ == "__main__":
    main()
