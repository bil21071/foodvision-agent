"""Central configuration for FoodVision-Agent.
Every value marked TUNE must be set from your own validation experiments
and reported in the paper (Section 5)."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = Path(os.getenv("FV_DB", ROOT / "foodvision.db"))
SHELF_LIFE_PATH = ROOT / "data" / "shelf_life.json"
DETECTOR_WEIGHTS = ROOT / "weights" / "detector_yolov8s.pt"
# Live video uses the small YOLOv8n by default: same mAP50 as YOLOv8s on your test set (0.814 vs 0.806),
# a little lower mAP50-95 (0.607 vs 0.656), about 3x less compute and 3.5x smaller in memory.
LIVE_DETECTORS = {"accurate (YOLOv8s)": DETECTOR_WEIGHTS,                     # default: no accuracy loss
                  "fast (YOLOv8n)": ROOT / "weights" / "detector_yolov8n.pt",
                  # appear in the app once trained with notebooks/FoodVision_v2_YOLO26_Colab.ipynb:
                  "YOLOv8s v2": ROOT / "weights" / "detector_yolov8s_v2.pt",
                  "YOLO26s v2": ROOT / "weights" / "detector_yolo26s_v2.pt",
                  "YOLO26n v2": ROOT / "weights" / "detector_yolo26n_v2.pt"}
FRESHNESS_WEIGHTS = ROOT / "weights" / "freshness.pt"
CHROMA_DIR = ROOT / "chroma_recipes"
LOG_PATH = ROOT / "logs" / "events.jsonl"

# ---- LLM / VLM -----------------------------------------------------------
# "ollama" (local, private, free) or "openai" (needs OPENAI_API_KEY)
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "ollama")
LLM_MODEL = os.getenv("LLM_MODEL", "llama3.1:8b")        # or gpt-4o-mini
VLM_MODEL = os.getenv("VLM_MODEL", "llava:7b")           # or gpt-4o
LLM_TEMPERATURE = 0.3

# ---- Perception ----------------------------------------------------------
CONF_THRESHOLD = 0.45      # TUNE: below this the VLM fallback is called
FRESHNESS_CLASSES = ["fresh", "aging", "spoiled"]
# fraction of default shelf life still assumed left, per visual freshness (rule-based fallback)
FRESHNESS_LIFE_FACTOR = {"fresh": 1.0, "aging": 0.5, "spoiled": 0.0}
# The freshness CNN was trained on photos of fresh and rotten fruit (Kaggle). Its verdict is only used for
# fruit and vegetables; for packaged or animal products (milk, egg, butter, meat...) it guesses, so those
# keep the FoodKeeper shelf life only. This also saves running the CNN on those boxes.
FRESHNESS_ITEMS = {"apple", "banana", "orange", "avocado", "strawberry", "blueberry", "grapes", "lime", "lemon",
                   "tomato", "potato", "sweet potato", "carrot", "corn", "cabbage", "cucumber", "capsicum",
                   "green beans", "spinach", "lettuce", "green leaves", "broccoli", "onion", "ginger", "mushroom",
                   "green chilly", "chili", "eggplant"}


def freshness_applies(name: str) -> bool:
    return name.lower().replace("_", " ").strip() in FRESHNESS_ITEMS

# ---- Live video (Live tab and perception/live.py) ----------------------------
CAMERA_SOURCE = os.getenv("FV_CAMERA") or None   # testing: a video file path instead of the camera
LIVE_DEVICE = os.getenv("FV_DEVICE", "auto")   # auto: Apple GPU (mps), else CUDA, else CPU
LIVE_IMGSZ = 640           # the size the detector was trained at: smaller is faster but loses accuracy
LIVE_IMGSZ_BUSY = 640      # same while Llama plans (lower it, e.g. 512, only if you accept fewer detections)
LIVE_MAX_DET = 300         # Ultralytics default; no detections are dropped
LIVE_DISPLAY_WIDTH = 960   # width of the frame sent to the browser
LIVE_CONF = 0.25           # same box threshold as the photo pipeline
LIVE_FRESH_EVERY = 5       # re-run the freshness CNN on every box each N frames (new boxes at once)
LIVE_WINDOW = 20           # frames in the sliding window used to decide what is "in view"
LIVE_MIN_SHARE = 0.6       # an item is in view when detected in >= 60% of the window's frames
AUTO_ADD_SECONDS = 1.5     # an item must stay in view this long before it is added automatically
AUTO_FORGET_SECONDS = 120  # out of view this long -> it can be added again later
AUTO_PLAN_DELAY = 5        # seconds without new items before recipes are planned automatically
AUTO_PLAN_MIN_GAP = 120    # at most one automatic plan every 2 minutes (Llama slows everything while it runs)
OLLAMA_KEEP_ALIVE = "2m"   # unload Llama from memory 2 minutes after its last use (frees ~5 GB)
OLLAMA_NUM_CTX = 2048      # context window: the planner prompt is ~700 tokens; a smaller window = smaller KV cache
OLLAMA_NUM_PREDICT = 700   # cap on generated tokens per answer (2 short recipes need ~300)

# ---- Voice (utils/voice.py): the computer's built-in voice -------------------
VOICE_NAME = os.getenv("FV_VOICE") or None   # e.g. "Samantha" (macOS: say -v '?' lists voices)
VOICE_RATE = 185           # words per minute

# ---- Learned remaining-shelf-life (RSL) fusion ------------------------------
# d_hat = w * r_vis + (1 - w) * d_rule,   w = s_kb^2 / (s_kb^2 + s_vis^2)
# r_vis : days left predicted from the image by the regression head
# d_rule: FoodKeeper days x freshness factor (the rule above)
RSL_CATEGORIES = {"avocado"}   # items the regression head was trained on; add e.g. "banana" if you
                               # train on your own daily photos. Other items use the rule only (w = 0).
RSL_MAE = 2.3871505511381703   # validation MAE (days) of the regression head, results/shelf_life_estimates.json
KB_REL_SPREAD = 0.3            # TUNE: typical error of the FoodKeeper prior as a fraction of its value

# ---- Use-first priority  P_i = ALPHA*exp(-d_i/TAU) + BETA*(1 - f_i) -------
ALPHA = 0.6                # TUNE (ALPHA + BETA = 1)
BETA = 0.4                 # TUNE
TAU = 2.0                  # TUNE: decay constant in days
TOP_K_URGENT = 5
URGENT_DAYS = 1            # "use today" alert threshold

# ---- Guardrails ----------------------------------------------------------
MAX_REGENERATIONS = 3
PANTRY_STAPLES = ["salt", "pepper", "oil", "cooking oil", "sugar", "water",
                  "soy sauce", "garlic", "onion", "chili", "flour", "rice",
                  "butter", "vinegar", "spices", "black pepper"]
ALLERGEN_KEYWORDS = {
    "peanut": ["peanut", "groundnut", "kacang"],
    "tree_nut": ["almond", "cashew", "walnut", "hazelnut", "pecan", "pistachio"],
    "dairy": ["milk", "cheese", "butter", "cream", "yogurt", "yoghurt", "ghee", "condensed"],
    "egg": ["egg", "mayonnaise"],
    "gluten": ["wheat", "flour", "bread", "pasta", "noodle", "barley", "roti"],
    "shellfish": ["prawn", "shrimp", "crab", "lobster", "udang", "squid", "sotong"],
    "fish": ["fish", "anchovy", "ikan", "salmon", "tuna", "sardine"],
    "soy": ["soy", "tofu", "tempeh", "edamame"],
}
