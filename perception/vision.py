"""Perception layer used at run time: YOLO detector -> freshness CNN -> VLM fallback.

detect(image) returns a list of structured items, e.g.
  {"name": "tomato", "conf": 0.88, "box": [x1,y1,x2,y2], "fresh_label": "aging",
   "fresh_probs": {...}, "fresh_score": 0.61, "printed_expiry": None, "source": "yolo"}
"""
import base64, io, json, re
from pathlib import Path
from PIL import Image

import config
from memory.inventory import fresh_score_from_probs

_VLM_ITEM_PROMPT = (
    "You see one cropped item from a household fridge or pantry. Reply with JSON only: "
    '{"name": "<common food name, singular, lowercase>", "category": "<dairy|fruit|vegetable|'
    'leafy_greens|meat|seafood|bakery|cooked|beverage|other>", "printed_expiry": "<YYYY-MM-DD or null>"}')
_VLM_SCENE_PROMPT = (
    "List every food item visible in this fridge/pantry photo. Reply with JSON only: "
    '{"items": [{"name": "<singular lowercase>", "qty": <int>, "freshness": "<fresh|aging|spoiled>"}]}')


def _parse_json(text: str):
    m = re.search(r"\{.*\}", text, re.S)
    return json.loads(m.group(0)) if m else {}


def _to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO(); img.convert("RGB").save(buf, format="PNG"); return buf.getvalue()


def vlm_query(img: Image.Image, prompt: str) -> dict:
    """Call the vision-language model (LLaVA via Ollama, or GPT-4o via OpenAI)."""
    if config.LLM_PROVIDER == "openai":
        from openai import OpenAI
        b64 = base64.b64encode(_to_png_bytes(img)).decode()
        r = OpenAI().chat.completions.create(
            model=config.VLM_MODEL, temperature=0,
            messages=[{"role": "user", "content": [
                {"type": "text", "text": prompt},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}]}])
        return _parse_json(r.choices[0].message.content)
    import ollama
    r = ollama.chat(model=config.VLM_MODEL, options={"temperature": 0},
                    messages=[{"role": "user", "content": prompt, "images": [_to_png_bytes(img)]}])
    return _parse_json(r["message"]["content"])


class FreshnessModel:
    """Loads weights/freshness.pt. Returns class probabilities and, if the model was trained with
    the regression head, predicted days left until end of shelf life."""
    def __init__(self, path=config.FRESHNESS_WEIGHTS, device: str = "cpu"):
        import torch, timm, torch.nn as nn
        from torchvision import transforms
        self.torch, self.device = torch, device
        ck = torch.load(path, map_location="cpu")
        self.classes, self.has_reg = ck["classes"], ck.get("has_reg", False)
        backbone = timm.create_model(ck["arch"], pretrained=False, num_classes=0)
        f = backbone.num_features

        class Net(nn.Module):
            def __init__(s):
                super().__init__(); s.backbone = backbone; s.cls = nn.Linear(f, len(ck["classes"]))
                s.reg = nn.Sequential(nn.Dropout(0.2), nn.Linear(f, 1))
            def forward(s, x):
                h = s.backbone(x); return s.cls(h), s.reg(h).squeeze(1)
        self.model = Net(); self.model.load_state_dict(ck["state_dict"], strict=False)
        self.model.to(device).eval()
        self.tf = transforms.Compose([transforms.Resize((224, 224)), transforms.ToTensor(),
                                      transforms.Normalize((0.485, 0.456, 0.406), (0.229, 0.224, 0.225))])

    def batch(self, crops: list) -> list[tuple[dict, float | None]]:
        """Several crops in one forward pass (used by the live video loop)."""
        if not crops:
            return []
        x = self.torch.stack([self.tf(c.convert("RGB")) for c in crops]).to(self.device)
        with self.torch.no_grad():
            logits, days = self.model(x)
        probs, days = logits.softmax(1).cpu(), days.reshape(-1).cpu()
        out = []
        for i in range(len(crops)):
            p = dict(zip(self.classes, probs[i].tolist()))
            if "rotten" in p:            # Kaggle naming -> our naming
                p["spoiled"] = p.pop("rotten")
            out.append((p, max(0.0, float(days[i])) if self.has_reg else None))
        return out

    def __call__(self, crop: Image.Image):
        return self.batch([crop])[0]


class VisionPipeline:
    def __init__(self, use_vlm_fallback=True):
        from ultralytics import YOLO
        self.detector = YOLO(str(config.DETECTOR_WEIGHTS))
        self.fresh = FreshnessModel() if Path(config.FRESHNESS_WEIGHTS).exists() else None
        self.use_vlm = use_vlm_fallback

    def detect(self, image) -> list[dict]:
        img = Image.open(image).convert("RGB") if isinstance(image, (str, Path)) else image.convert("RGB")
        res = self.detector.predict(img, conf=0.25, verbose=False)[0]
        items = []
        for b in res.boxes:
            x1, y1, x2, y2 = [int(v) for v in b.xyxy[0].tolist()]
            conf = float(b.conf[0]); name = res.names[int(b.cls[0])]
            crop = img.crop((x1, y1, x2, y2))
            item = {"name": name, "conf": round(conf, 3), "box": [x1, y1, x2, y2],
                    "printed_expiry": None, "source": "yolo"}
            if self.fresh and config.freshness_applies(name):
                probs, days_vis = self.fresh(crop)
                item["days_left_vis"] = round(days_vis, 2) if days_vis is not None else None
                item["fresh_probs"] = {k: round(v, 3) for k, v in probs.items()}
                item["fresh_label"] = max(probs, key=probs.get)
                item["fresh_score"] = round(fresh_score_from_probs(probs), 3)
            if self.use_vlm and conf < config.CONF_THRESHOLD:   # Algorithm 1, line 4
                try:
                    v = vlm_query(crop, _VLM_ITEM_PROMPT)
                    if v.get("name"):
                        item.update(name=v["name"], category=v.get("category"),
                                    printed_expiry=v.get("printed_expiry") or None, source="vlm")
                except Exception as e:  # VLM unavailable -> keep detector label
                    item["vlm_error"] = str(e)
            items.append(item)
        return items


def vlm_zero_shot_scene(image) -> list[dict]:
    """Baseline B3: the VLM reads the whole fridge photo, no fine-tuned detector."""
    img = Image.open(image).convert("RGB") if isinstance(image, (str, Path)) else image
    out = vlm_query(img, _VLM_SCENE_PROMPT).get("items", [])
    score = {"fresh": 1.0, "aging": 0.5, "spoiled": 0.0}
    return [{"name": i.get("name", "").lower(), "qty": i.get("qty", 1),
             "fresh_label": i.get("freshness", "fresh"),
             "fresh_score": score.get(i.get("freshness", "fresh"), 1.0), "source": "vlm_scene"}
            for i in out if i.get("name")]
