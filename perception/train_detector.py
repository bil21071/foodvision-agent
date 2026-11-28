"""Fine-tune a YOLO item detector (Section 5.2, step 1). Works for YOLOv8, YOLO11 and YOLO26.

  python perception/train_detector.py --data path/to/data.yaml --model yolov8n.pt
  python perception/train_detector.py --data path/to/data.yaml --model yolov8s.pt --batch 8
  # dataset v2 (public + own fridge photos) and the newer YOLO26, kept apart by --name:
  python perception/train_detector.py --data v2/data.yaml --model yolov8s.pt --name yolov8s_v2
  python perception/train_detector.py --data v2/data.yaml --model yolo26s.pt --name yolo26s_v2
`data.yaml` is what Roboflow / CVAT export in "YOLOv8" format (train/valid/test).
Each run writes results/detector_<name>.json and weights/detector_<name>.pt; add --set_default to
also make it the app's weights/detector.pt.

Windows note: everything runs inside main() behind `if __name__ == "__main__"`, because Windows
starts data-loading workers by re-importing this file; without the guard training crashes.
"""
import argparse, json, os, shutil
from pathlib import Path


def main():
    from ultralytics import YOLO
    p = argparse.ArgumentParser()
    p.add_argument("--data", required=True)
    p.add_argument("--model", default="yolov8n.pt")       # COCO-pretrained weights
    p.add_argument("--epochs", type=int, default=100)
    p.add_argument("--imgsz", type=int, default=640)
    p.add_argument("--batch", type=int, default=16)        # 6 GB GPU: 16 for yolov8n, 8 for yolov8s
    p.add_argument("--patience", type=int, default=20)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--workers", type=int, default=2 if os.name == "nt" else 4)
    p.add_argument("--name", default=None, help="run name; default = model name (e.g. yolov8s)")
    p.add_argument("--dataset", default=None, help="label stored in the results JSON, e.g. v1 or v2")
    p.add_argument("--set_default", action="store_true", help="also copy the weights to weights/detector.pt")
    a = p.parse_args()
    name = a.name or Path(a.model).stem

    model = YOLO(a.model)
    model.train(data=a.data, epochs=a.epochs, imgsz=a.imgsz, batch=a.batch, workers=a.workers,
                patience=a.patience, seed=a.seed, deterministic=True,
                project=str(Path("runs/detect").resolve()), name=name, exist_ok=True,
                # augmentation (justify in Section 5.1)
                fliplr=0.5, hsv_v=0.4, degrees=10, mosaic=1.0)

    # take the folder Ultralytics really used: newer versions nest a relative project path
    best = Path(model.trainer.save_dir) / "weights" / "best.pt"
    epochs_run = int(getattr(model.trainer, "epoch", -1)) + 1
    model = YOLO(str(best))
    m = model.val(data=a.data, split="test", imgsz=a.imgsz, workers=a.workers)
    speed = m.speed  # ms per image: preprocess, inference, postprocess
    results = {
        "model": a.model, "name": name, "dataset": a.dataset or Path(a.data).parent.name, "batch": a.batch,
        "epochs_run": epochs_run,
        "precision": float(m.box.mp), "recall": float(m.box.mr),
        "mAP50": float(m.box.map50), "mAP50_95": float(m.box.map),
        "fps": 1000.0 / max(1e-6, sum(speed.values())),
        "per_class_mAP50_95": {model.names[i]: float(v) for i, v in enumerate(m.box.maps)},
    }
    Path("results").mkdir(exist_ok=True)
    out = Path("results") / f"detector_{name}.json"
    out.write_text(json.dumps(results, indent=2))
    Path("weights").mkdir(exist_ok=True)
    shutil.copy(best, f"weights/detector_{name}.pt")
    if a.set_default:
        shutil.copy(best, "weights/detector.pt")
    print(json.dumps(results, indent=2), f"\nSaved -> {out} and weights/detector_{name}.pt"
          + (" (also weights/detector.pt)" if a.set_default else ""))


if __name__ == "__main__":
    main()
