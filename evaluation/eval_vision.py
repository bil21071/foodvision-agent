"""Compare the fine-tuned detector with baseline B3 (VLM zero-shot) on the SAME test images.

Uses image-level item counting (class name + count), which is the only fair comparison
because a VLM returns names, not boxes. YOLO's own box metrics come from train_detector.py.

  python -m evaluation.eval_vision --images data/test/images --labels data/test/labels --names data.yaml
"""
import argparse, collections, json, time
from pathlib import Path
import yaml


def gt_counts(label_file, names):
    c = collections.Counter()
    if label_file.exists():
        for line in label_file.read_text().splitlines():
            if line.strip():
                c[names[int(line.split()[0])].lower()] += 1
    return c


def score(pred, gt):
    tp = sum(min(pred[k], gt[k]) for k in gt)
    return tp, sum(pred.values()) - tp, sum(gt.values()) - tp


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", required=True); ap.add_argument("--labels", required=True)
    ap.add_argument("--names", required=True, help="data.yaml with class names")
    ap.add_argument("--limit", type=int, default=100)
    a = ap.parse_args()
    names = yaml.safe_load(open(a.names))["names"]
    names = names if isinstance(names, list) else [names[i] for i in sorted(names)]
    from perception.vision import VisionPipeline, vlm_zero_shot_scene
    vp = VisionPipeline(use_vlm_fallback=False)
    tot = {"yolo": [0, 0, 0, 0.0], "vlm_zero_shot": [0, 0, 0, 0.0]}
    imgs = sorted(p for p in Path(a.images).iterdir() if p.suffix.lower() in {".jpg", ".jpeg", ".png"})[:a.limit]
    for img in imgs:
        gt = gt_counts(Path(a.labels) / (img.stem + ".txt"), names)
        for key, fn in [("yolo", vp.detect), ("vlm_zero_shot", vlm_zero_shot_scene)]:
            t0 = time.perf_counter(); out = fn(str(img)); dt = time.perf_counter() - t0
            pred = collections.Counter()
            for d in out:
                pred[d["name"].lower()] += int(d.get("qty", 1)) if key == "vlm_zero_shot" else 1
            tp, fp, fn_ = score(pred, gt)
            t = tot[key]; t[0] += tp; t[1] += fp; t[2] += fn_; t[3] += dt
    res = {}
    for k, (tp, fp, fn_, secs) in tot.items():
        pr, rc = tp / max(1, tp + fp), tp / max(1, tp + fn_)
        res[k] = {"precision": pr, "recall": rc, "f1": 2 * pr * rc / max(1e-9, pr + rc), "fps": len(imgs) / max(1e-9, secs)}
    Path("results").mkdir(exist_ok=True)
    json.dump(res, open("results/vision_vs_vlm.json", "w"), indent=2); print(json.dumps(res, indent=2))


if __name__ == "__main__":
    main()
