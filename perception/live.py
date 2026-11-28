"""Real-time perception: the same detector and freshness CNN as perception/vision.py, run on a live
camera stream.

    LiveDetector.process(frame)  -> annotated frame + this frame's detections
    LiveDetector.stable_items()  -> items seen steadily over the last LIVE_WINDOW frames, with a count,
                                    ready for the inventory (Inventory.upsert / the "live" event)

Per frame: YOLO on every frame (Apple GPU "mps" when available). The freshness CNN runs on all boxes
every LIVE_FRESH_EVERY frames and at once on any new box; in between, a box reuses the result of the
overlapping box of the same class (IoU >= 0.3). An item counts as "in view" when it was detected in at
least LIVE_MIN_SHARE of the window, which removes one-frame flickers. The VLM fallback (LLaVA) is too
slow to run per frame, so it runs once per low-confidence item when the items are added (finalize()).

Stand-alone viewer (also handy for recording the demo video):
    python -m perception.live                    # built-in camera
    python -m perception.live --source 1         # iPhone (Continuity Camera) or a USB camera
    python -m perception.live --source clip.mp4 --save annotated.mp4
"""
import argparse, statistics, time
from collections import Counter, deque

import cv2
import numpy as np
from PIL import Image

import config
from memory.inventory import ShelfLifeKB, fresh_score_from_probs, fuse_days

COLOURS = {"fresh": (60, 190, 60), "aging": (0, 165, 255), "spoiled": (50, 50, 235), None: (170, 170, 170)}  # BGR
FONT = cv2.FONT_HERSHEY_DUPLEX


def estimate_days(kb: ShelfLifeKB, name: str, label: str | None, days_vis: float | None) -> float:
    """Days of shelf life left, the same rule as Inventory.estimate_expiry (Equation 1, no printed date)."""
    base = kb.days(name)
    d = base * config.FRESHNESS_LIFE_FACTOR.get(label or "fresh", 1.0)
    if days_vis is not None and name.lower().strip() in config.RSL_CATEGORIES:
        d, _ = fuse_days(d, max(0.0, float(days_vis)), base)
    return max(0.0, d)


def days_text(d: float, label: str | None = None) -> str:
    if label == "spoiled" or d < 0.5:
        return "use today or discard"
    n = round(d)
    return f"~{n} day left" if n == 1 else f"~{n} days left"


def pick_device(want: str = config.LIVE_DEVICE) -> str:
    if want != "auto":
        return want
    import torch
    if torch.backends.mps.is_available():
        return "mps"
    return "cuda:0" if torch.cuda.is_available() else "cpu"


def _iou(a, b) -> float:
    ix = max(0, min(a[2], b[2]) - max(a[0], b[0])); iy = max(0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


class LiveDetector:
    def __init__(self, device: str | None = None, weights=None):
        from pathlib import Path
        from ultralytics import YOLO
        from perception.vision import FreshnessModel
        self.device = device or pick_device()
        self.weights = Path(weights or config.DETECTOR_WEIGHTS)
        self.detector = YOLO(str(self.weights))
        self.kb = ShelfLifeKB()
        self.imgsz = config.LIVE_IMGSZ
        self.fresh = None
        if Path(config.FRESHNESS_WEIGHTS).exists():
            try:
                self.fresh = FreshnessModel(device=self.device)
            except Exception:                                   # e.g. an op missing on mps -> CPU
                self.fresh = FreshnessModel(device="cpu")
        self.reset()

    def free_gpu_cache(self):
        """Give unused Apple-GPU / CUDA memory back (cached blocks from earlier frames)."""
        try:
            import torch
            if self.device == "mps":
                torch.mps.empty_cache()
            elif self.device.startswith("cuda"):
                torch.cuda.empty_cache()
        except Exception:
            pass

    def reset(self):
        self.window = deque(maxlen=config.LIVE_WINDOW)   # per frame: {name: [det, ...]}
        self.best_crop = {}                               # name -> (conf, PIL crop) for the VLM
        self.prev = []                                    # last frame's detections (freshness reuse)
        self.frame_no, self.fps, self._t = 0, 0.0, None

    # ------------------------------------------------------------------ per frame
    def _detect(self, frame):
        kw = dict(conf=config.LIVE_CONF, imgsz=self.imgsz, max_det=config.LIVE_MAX_DET, verbose=False)
        try:
            return self.detector.predict(frame, device=self.device, **kw)[0]
        except Exception:
            if self.device == "cpu":
                raise
            self.device = "cpu"                           # GPU backend failed: carry on on the CPU
            return self.detector.predict(frame, device="cpu", **kw)[0]

    def process(self, frame: np.ndarray, draw: bool = True) -> tuple[np.ndarray, list[dict]]:
        """frame: BGR image from OpenCV. Returns (annotated BGR frame, detections); with draw=False the
        frame comes back as it is (the web app draws the boxes in the browser)."""
        res = self._detect(frame)
        rgb = Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))
        dets = []
        for b in res.boxes:
            x1, y1, x2, y2 = [int(v) for v in b.xyxy[0].tolist()]
            if x2 - x1 < 4 or y2 - y1 < 4:
                continue
            dets.append({"name": res.names[int(b.cls[0])], "conf": round(float(b.conf[0]), 3),
                         "box": [x1, y1, x2, y2], "fresh_probs": None, "days_left_vis": None})

        if self.fresh and dets:
            todo = []
            refresh_all = self.frame_no % config.LIVE_FRESH_EVERY == 0
            for d in dets:
                if not config.freshness_applies(d["name"]):
                    continue                                # packaged / animal product: shelf life only
                old = None if refresh_all else max(
                    (p for p in self.prev if p["name"] == d["name"] and p.get("fresh_probs")),
                    key=lambda p: _iou(p["box"], d["box"]), default=None)
                if old is not None and _iou(old["box"], d["box"]) >= 0.3:
                    d["fresh_probs"], d["days_left_vis"] = old["fresh_probs"], old["days_left_vis"]
                else:
                    todo.append(d)
            for d, (probs, days) in zip(todo, self.fresh.batch([rgb.crop(tuple(d["box"])) for d in todo])):
                d["fresh_probs"], d["days_left_vis"] = probs, days
        for d in dets:
            if d["fresh_probs"]:
                d["fresh_label"] = max(d["fresh_probs"], key=d["fresh_probs"].get)
                d["fresh_score"] = fresh_score_from_probs(d["fresh_probs"])
            d["days_left_est"] = estimate_days(self.kb, d["name"], d.get("fresh_label"), d.get("days_left_vis"))
            if d["conf"] > self.best_crop.get(d["name"], (0, None))[0]:
                self.best_crop[d["name"]] = (d["conf"], rgb.crop(tuple(d["box"])))

        frame_items = {}
        for d in dets:
            frame_items.setdefault(d["name"], []).append(d)
        self.window.append(frame_items)
        seen = {n for f in self.window for n in f}
        self.best_crop = {n: c for n, c in self.best_crop.items() if n in seen}
        self.prev, self.frame_no = dets, self.frame_no + 1

        now = time.perf_counter()
        if self._t is not None:
            self.fps = 0.9 * self.fps + 0.1 / max(1e-6, now - self._t) if self.fps else 1 / max(1e-6, now - self._t)
        self._t = now
        return (self.annotate(frame, dets) if draw else frame), dets

    def annotate(self, frame: np.ndarray, dets: list[dict]) -> np.ndarray:
        """Big coloured boxes: green fresh, orange aging, red spoiled. Each box has a label with the
        item, confidence, freshness, a freshness bar and the estimated shelf life left."""
        out = frame.copy()
        H, W = out.shape[:2]
        s = max(0.6, W / 1280)
        tint = out.copy()
        for d in dets:
            x1, y1, x2, y2 = d["box"]
            cv2.rectangle(tint, (x1, y1), (x2, y2), COLOURS.get(d.get("fresh_label"), COLOURS[None]), -1)
        cv2.addWeighted(tint, 0.18, out, 0.82, 0, out)              # light colour wash inside each box
        for d in sorted(dets, key=lambda d: d["conf"]):
            x1, y1, x2, y2 = d["box"]; lab = d.get("fresh_label")
            c = COLOURS.get(lab, COLOURS[None])
            t = max(3, int(4 * s))
            cv2.rectangle(out, (x1, y1), (x2, y2), c, t)
            L = max(12, int(0.22 * min(x2 - x1, y2 - y1)))           # thick corner brackets
            for (cx, cy, dx, dy) in ((x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)):
                cv2.line(out, (cx, cy), (cx + dx * L, cy), c, t + 4)
                cv2.line(out, (cx, cy), (cx, cy + dy * L), c, t + 4)
            line1 = f"{d['name'].replace('_', ' ').upper()}  {d['conf']:.0%}"
            line2 = (f"{lab.upper()}  |  {days_text(d.get('days_left_est', 0), lab)}" if lab
                     else f"SHELF LIFE  |  {days_text(d.get('days_left_est', 0))}")
            f1, f2 = 0.85 * s, 0.62 * s
            (w1, h1), _ = cv2.getTextSize(line1, FONT, f1, 2)
            (w2, h2), _ = cv2.getTextSize(line2, FONT, f2, 1)
            pad, bar = int(8 * s), int(7 * s) if d.get("fresh_score") is not None else 0
            bw, bh = max(w1, w2) + 2 * pad, h1 + h2 + bar + 4 * pad
            bx = min(max(0, x1 - t // 2), W - bw)
            by = y1 - bh if y1 - bh >= 0 else min(y2, H - bh)      # above the box, else below it
            cv2.rectangle(out, (bx, by), (bx + bw, by + bh), c, -1)
            cv2.putText(out, line1, (bx + pad, by + pad + h1), FONT, f1, (255, 255, 255), 2, cv2.LINE_AA)
            cv2.putText(out, line2, (bx + pad, by + 2 * pad + h1 + h2), FONT, f2, (255, 255, 255), 1, cv2.LINE_AA)
            if bar:                                                # freshness bar: full = fresh
                yb = by + 3 * pad + h1 + h2
                cv2.rectangle(out, (bx + pad, yb), (bx + bw - pad, yb + bar), (255, 255, 255), 1)
                fill = int((bw - 2 * pad) * float(d["fresh_score"]))
                cv2.rectangle(out, (bx + pad, yb), (bx + pad + fill, yb + bar), (255, 255, 255), -1)

        hh = int(40 * s)                                           # top bar
        cv2.rectangle(out, (0, 0), (W, hh), (25, 25, 25), -1)
        cv2.circle(out, (int(20 * s), hh // 2), int(7 * s), (40, 40, 230), -1)
        stable = self.stable_items()
        hud = f"LIVE   {self.fps:4.1f} FPS  {self.device}   |   in view: " + (
            ", ".join(f"{i['name'].replace('_', ' ')} x{i['qty']}" for i in stable) or "-")
        cv2.putText(out, hud, (int(36 * s), int(hh * 0.68)), FONT, 0.7 * s, (255, 255, 255), 1, cv2.LINE_AA)
        x = int(10 * s); y = H - int(12 * s)                        # legend
        for name, key in (("fresh", "fresh"), ("aging", "aging"), ("spoiled", "spoiled"), ("packaged: shelf life", None)):
            (tw, th), _ = cv2.getTextSize(name, FONT, 0.6 * s, 1)
            cv2.rectangle(out, (x - 4, y - th - 8), (x + int(22 * s) + tw + 6, y + 6), (25, 25, 25), -1)
            cv2.rectangle(out, (x, y - th - 2), (x + int(16 * s), y + 2), COLOURS[key], -1)
            cv2.putText(out, name, (x + int(22 * s), y), FONT, 0.6 * s, (255, 255, 255), 1, cv2.LINE_AA)
            x += int(22 * s) + tw + int(24 * s)
        return out

    # ------------------------------------------------------------------ over the window
    def stable_items(self) -> list[dict]:
        """Items detected in >= LIVE_MIN_SHARE of the window; qty = median count per frame."""
        n = len(self.window)
        if n == 0:
            return []
        frames_seen = Counter(name for f in self.window for name in f)
        items = []
        for name, k in frames_seen.items():
            if k / n < config.LIVE_MIN_SHARE:
                continue
            dets = [d for f in self.window for d in f.get(name, [])]
            item = {"name": name, "qty": max(1, round(statistics.median(len(f[name]) for f in self.window if name in f))),
                    "conf": max(d["conf"] for d in dets), "printed_expiry": None, "source": "yolo-live"}
            probs = [d["fresh_probs"] for d in dets if d.get("fresh_probs")]
            if probs:
                avg = {c: sum(p[c] for p in probs) / len(probs) for c in probs[0]}
                item["fresh_probs"] = {c: round(v, 3) for c, v in avg.items()}
                item["fresh_label"] = max(avg, key=avg.get)
                item["fresh_score"] = round(fresh_score_from_probs(avg), 3)
            days = [d["days_left_vis"] for d in dets if d.get("days_left_vis") is not None]
            item["days_left_vis"] = round(sum(days) / len(days), 2) if days else None
            item["days_left_est"] = round(estimate_days(self.kb, name, item.get("fresh_label"), item["days_left_vis"]), 1)
            items.append(item)
        return sorted(items, key=lambda i: -i["conf"])

    def finalize(self, items: list[dict], use_vlm: bool = True) -> list[dict]:
        """Before adding to the inventory: ask the VLM about low-confidence items (Algorithm 1, line 4),
        using the best crop of each one seen in the window."""
        out = []
        for it in items:
            it = dict(it)
            crop = self.best_crop.get(it["name"], (0, None))[1]
            if use_vlm and crop is not None and it["conf"] < config.CONF_THRESHOLD:
                try:
                    from perception.vision import vlm_query, _VLM_ITEM_PROMPT
                    v = vlm_query(crop, _VLM_ITEM_PROMPT)
                    if v.get("name"):
                        it.update(name=v["name"], category=v.get("category"),
                                  printed_expiry=v.get("printed_expiry") or None, source="vlm-live")
                except Exception as e:
                    it["vlm_error"] = str(e)[:200]
            out.append(it)
        return out


_RANK = {"fresh": 0, "aging": 1, "spoiled": 2}


class AutoAdder:
    """Decides when the live camera should change the inventory, so nobody has to press a button.

    An item is added once it has been steadily in view (stable_items) for AUTO_ADD_SECONDS. After that it
    is only touched again if more of it are seen or it looks worse (fresh -> aging -> spoiled), each change
    again held for AUTO_ADD_SECONDS. Counts never go down on their own: an item leaving the picture is not
    an item eaten. An item out of view for AUTO_FORGET_SECONDS can be added again later.
    step() returns the changes, each with a sentence for the voice."""
    def __init__(self, hold=config.AUTO_ADD_SECONDS, forget=config.AUTO_FORGET_SECONDS):
        self.hold, self.forget = hold, forget
        self.added: dict[str, dict] = {}       # name -> {"qty", "rank", "last_seen"}
        self.pending: dict[str, tuple] = {}    # name -> (signature, since)

    def step(self, items: list[dict], now: float | None = None) -> list[dict]:
        from utils.voice import plural
        now = time.time() if now is None else now
        changes, seen = [], set()
        for it in items:
            n = it["name"]; seen.add(n)
            rank, rec = _RANK.get(it.get("fresh_label"), 0), self.added.get(n)
            if rec:
                rec["last_seen"] = now
            if rec is None:
                kind = "new"
            elif it["qty"] > rec["qty"]:
                kind = "more"
            elif rank > rec["rank"]:
                kind = "worse"
            else:
                self.pending.pop(n, None); continue
            sig = (kind, it["qty"], rank)
            p = self.pending.get(n)
            if p is None or p[0] != sig:
                self.pending[n] = (sig, now); continue
            if now - p[1] < self.hold:
                continue
            qty, rank = max(it["qty"], rec["qty"] if rec else 0), max(rank, rec["rank"] if rec else 0)
            self.added[n] = {"qty": qty, "rank": rank, "last_seen": now}
            self.pending.pop(n, None)
            name = n.replace("_", " ")
            label = it.get("fresh_label")
            if kind == "new":
                say = f"Added {qty} {plural(n, qty)}" if qty > 1 else f"Added {name}"
                say += {"spoiled": ". It looks spoiled", "aging": ". It is getting old"}.get(label, "")
            elif kind == "more":
                say = f"Now {qty} {plural(n, qty)}"
            else:
                say = (f"The {name} looks spoiled. Check it before eating" if label == "spoiled"
                       else f"The {name} is getting old. Use it soon")
            changes.append({"item": {**it, "qty": qty}, "kind": kind, "say": say})
        for n in [n for n in self.pending if n not in seen]:
            self.pending.pop(n)
        for n in [n for n, r in self.added.items() if now - r["last_seen"] > self.forget]:
            self.added.pop(n)
        return changes


def open_camera(source):
    """source: camera index (int or digit string) or a video file path."""
    src = int(source) if str(source).isdigit() else str(source)
    for _ in range(3):                                 # the previous run may still be releasing it
        cap = cv2.VideoCapture(src)
        if cap.isOpened():
            if isinstance(src, int):
                cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280); cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
            return cap
        cap.release(); time.sleep(0.4)
    return None


def main():
    ap = argparse.ArgumentParser(description="Live FoodVision viewer (press q to quit)")
    ap.add_argument("--source", default="0", help="camera index or video file")
    ap.add_argument("--save", help="write the annotated video to this .mp4 file")
    ap.add_argument("--no_window", action="store_true", help="do not open a window (with --save)")
    a = ap.parse_args()
    cap = open_camera(a.source)
    if cap is None:
        raise SystemExit(f"Could not open {a.source!r}. On a Mac, allow camera access for Terminal in "
                         "System Settings > Privacy & Security > Camera.")
    live, writer = LiveDetector(), None
    print(f"Running on {live.device}. Press q in the video window to stop.")
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            out, _ = live.process(frame)
            if a.save:
                if writer is None:
                    fps = cap.get(cv2.CAP_PROP_FPS) or 20
                    writer = cv2.VideoWriter(a.save, cv2.VideoWriter_fourcc(*"mp4v"), fps, (out.shape[1], out.shape[0]))
                writer.write(out)
            if not a.no_window:
                cv2.imshow("FoodVision live", out)
                if cv2.waitKey(1) & 0xFF == ord("q"):
                    break
    finally:
        cap.release()
        if writer is not None:
            writer.release()
        cv2.destroyAllWindows()
    print("In view at the end:", live.stable_items())


if __name__ == "__main__":
    main()
