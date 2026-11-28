"""Compare four estimates of days left on the RSL test split (new table in Section VI).

  1. Prior     : FoodKeeper-style prior = mean total shelf life (from TRAIN specimens) - days since purchase
  2. Rule      : min(prior, L x factor(predicted freshness label))   (fresh 1, aging 0.5, spoiled 0)
  3. Learned   : regression head of the freshness model
  4. Fused     : inverse-variance fusion of Rule and Learned (Equation 1), weight from the VAL MAE

  python -m evaluation.eval_shelf_life --rsl_csv data/rsl.csv --weights weights/freshness.pt
"""
import argparse, json
from pathlib import Path
import numpy as np, pandas as pd
from PIL import Image
import config
from perception.vision import FreshnessModel

ap = argparse.ArgumentParser()
ap.add_argument("--rsl_csv", required=True); ap.add_argument("--weights", default=str(config.FRESHNESS_WEIGHTS))
a = ap.parse_args()
df = pd.read_csv(a.rsl_csv); m = FreshnessModel(a.weights)
assert m.has_reg, "train with --rsl_csv first so the model has a regression head"
L = df[df.split == "train"].groupby("specimen").total_life.first().mean()


def predict(part):
    out = []
    for r in part.itertuples():
        probs, days = m(Image.open(r.path))
        out.append((max(probs, key=probs.get), days))
    return out


def estimates(part, preds, w):
    prior = np.maximum(0, L - part.day.values)
    lab = np.array([p[0] for p in preds]); learned = np.array([p[1] for p in preds])
    factor = np.vectorize(config.FRESHNESS_LIFE_FACTOR.get)(lab)
    rule = np.minimum(prior, L * factor)
    fused = w * learned + (1 - w) * rule
    return {"Prior (FoodKeeper-style)": prior, "Rule (prior x freshness factor)": rule,
            "Learned regression": learned, "Fused (Eq. 1)": fused}


val, test = df[df.split == "val"], df[df.split == "test"]
pv = predict(val)
mae_vis = float(np.abs(np.array([p[1] for p in pv]) - val.days_left.values).mean())
s_kb, s_vis = config.KB_REL_SPREAD * L, mae_vis
w = s_kb ** 2 / (s_kb ** 2 + s_vis ** 2)
pt = predict(test); y = test.days_left.values
res = {name: {"MAE_days": float(np.abs(e - y).mean()), "RMSE_days": float(np.sqrt(((e - y) ** 2).mean()))}
       for name, e in estimates(test, pt, w).items()}
res["_info"] = {"mean_total_life_days": float(L), "val_mae_learned": mae_vis, "fusion_weight_w": w,
                "n_test_photos": int(len(test)), "n_test_specimens": int(test.specimen.nunique())}
Path("results").mkdir(exist_ok=True); json.dump(res, open("results/shelf_life_estimates.json", "w"), indent=2)
print(json.dumps(res, indent=2))
print(f"Set config.RSL_MAE = {mae_vis:.2f} (validation MAE) before running the app and simulation.")
