"""Compare detector runs on the SAME test set (Table: detector comparison).

    python -m evaluation.compare_detectors                      # every results/detector_*.json
    python -m evaluation.compare_detectors --runs yolov8s yolov8s_v2 yolo26s_v2

Datasets v1 and v2 share an identical valid/test split (v2 = v1 + 73 own-fridge photos, all in train),
so differences come from the training data or the model, not from a different test set.
Writes results/detector_comparison.csv, results/detector_per_class.csv and results/detector_comparison.png.
"""
import argparse, json
from pathlib import Path

import pandas as pd

FOCUS = ["eggplant", "green chilly", "apple", "banana", "milk"]    # classes with own-fridge photos in v2


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", nargs="*", help="run names, e.g. yolov8s yolov8s_v2 yolo26s_v2")
    ap.add_argument("--results", default="results")
    a = ap.parse_args()
    files = ([Path(a.results) / f"detector_{r}.json" for r in a.runs] if a.runs
             else sorted(Path(a.results).glob("detector_*.json")))
    runs = {}
    for f in files:
        d = json.loads(f.read_text())
        runs[d.get("name") or f.stem.replace("detector_", "")] = d
    if not runs:
        raise SystemExit("No results/detector_*.json found")
    overall = pd.DataFrame([{"run": n, "model": d["model"], "dataset": d.get("dataset", "v1"),
                             "precision": d["precision"], "recall": d["recall"], "mAP50": d["mAP50"],
                             "mAP50_95": d["mAP50_95"], "fps": d.get("fps")} for n, d in runs.items()]).round(3)
    per = pd.DataFrame({n: d["per_class_mAP50_95"] for n, d in runs.items()}).round(3)
    print("Overall (test set)\n", overall.to_string(index=False))
    print("\nPer-class mAP50-95, classes that got own-fridge photos in v2\n", per.loc[[c for c in FOCUS if c in per.index]].to_string())
    if len(runs) > 1:
        base = next(iter(runs))
        for n in list(runs)[1:]:
            delta = (per[n] - per[base]).sort_values()
            print(f"\n{n} vs {base}: biggest gains\n{delta.tail(5).round(3).to_string()}\nbiggest drops\n{delta.head(5).round(3).to_string()}")
    out = Path(a.results); overall.to_csv(out / "detector_comparison.csv", index=False); per.to_csv(out / "detector_per_class.csv")
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        ax = overall.set_index("run")[["mAP50", "mAP50_95"]].plot.bar(figsize=(7, 4), rot=0, color=["#2ee6ff", "#9cff3d"])
        ax.set_ylim(0, 1); ax.set_ylabel("score on the shared test set"); ax.set_title("Detector comparison")
        for c in ax.containers: ax.bar_label(c, fmt="%.3f", fontsize=8)
        plt.tight_layout(); plt.savefig(out / "detector_comparison.png", dpi=160)
        print(f"\nSaved {out / 'detector_comparison.png'}")
    except Exception as e:
        print("No chart:", e)


if __name__ == "__main__":
    main()
