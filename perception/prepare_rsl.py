"""Build a remaining-shelf-life (RSL) CSV from the 'Hass' Avocado Ripening Photographic Dataset.

Download: https://data.mendeley.com/datasets/3xd9n945v8  (DOI 10.17632/3xd9n945v8.1)
It contains 14,710 photos of 478 avocados photographed daily and an Excel sheet listing, for each
photo: filename, sample number, storage group, ripening stage (1-5) and the day it was taken.
Stage 4 marks the end of shelf life, so for every photo:  days_left = (first day the sample
reached stage 4) - (day of this photo).  Photos taken after that day are dropped.

The split is SPECIMEN-DISJOINT (every photo of one avocado goes to the same split); splitting
photos at random would leak near-identical images of the same fruit into the test set.

  python perception/prepare_rsl.py --excel avocado/labels.xlsx --images avocado/images --out data/rsl.csv
Column names are detected by keyword; pass --col_* if detection fails (the script prints the columns).

You can append your OWN daily photos of local items (e.g. banana, tomato) in the same CSV format:
  path,days_left,day,total_life,specimen,item,split   (day = days since you bought it)
"""
import argparse, random
from pathlib import Path
import pandas as pd


def find(cols, *keys):
    for c in cols:
        if all(k in c.lower() for k in keys):
            return c
    return None


ap = argparse.ArgumentParser()
ap.add_argument("--excel", required=True); ap.add_argument("--images", required=True)
ap.add_argument("--out", default="data/rsl.csv"); ap.add_argument("--seed", type=int, default=42)
ap.add_argument("--col_file"); ap.add_argument("--col_sample"); ap.add_argument("--col_stage"); ap.add_argument("--col_day")
a = ap.parse_args()

df = pd.read_excel(a.excel)
print("Columns found:", list(df.columns))
cf = a.col_file or find(df.columns, "file") or find(df.columns, "name")
cs = a.col_sample or find(df.columns, "sample")
cr = a.col_stage or find(df.columns, "ripen") or find(df.columns, "stage") or find(df.columns, "class")
cd = a.col_day or find(df.columns, "day")
assert all([cf, cs, cr, cd]), f"Could not detect columns (file={cf}, sample={cs}, stage={cr}, day={cd}); pass --col_*"
print(f"Using file={cf!r} sample={cs!r} stage={cr!r} day={cd!r}")

rows = []
for sample, g in df.groupby(cs):
    end = g.loc[g[cr] >= 4, cd]
    if end.empty:
        continue                                   # never reached end of shelf life: no label
    end_day = end.min()
    for _, r in g.iterrows():
        dl = end_day - r[cd]
        if dl < 0:
            continue
        path = Path(a.images) / str(r[cf])
        if path.suffix == "":
            path = path.with_suffix(".jpg")
        rows.append({"path": str(path), "days_left": float(dl), "day": float(r[cd] - g[cd].min()),
                     "total_life": float(end_day - g[cd].min()), "specimen": f"avocado_{sample}", "item": "avocado"})
out = pd.DataFrame(rows)
specs = sorted(out.specimen.unique()); random.Random(a.seed).shuffle(specs)
n = len(specs); split = {s: ("train" if i < 0.7 * n else "val" if i < 0.85 * n else "test") for i, s in enumerate(specs)}
out["split"] = out.specimen.map(split)
missing = (~out.path.map(lambda p: Path(p).exists())).sum()
Path(a.out).parent.mkdir(parents=True, exist_ok=True); out.to_csv(a.out, index=False)
print(f"Wrote {len(out)} labelled photos from {n} specimens to {a.out}; missing image files: {missing}")
print(out.groupby("split").agg(photos=("path", "size"), specimens=("specimen", "nunique"), mean_days=("days_left", "mean")).round(2))
