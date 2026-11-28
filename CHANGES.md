# Changes made to the original code zip (10 Nov 2026)

Everything was run before the copy to this folder: the memory layer, the guardrail, the LangGraph
routes (photo, tick, feedback) and every tab of the app with a stand-in LLM; both training scripts,
`prepare_rsl.py`, `eval_shelf_life.py` and the vision pipeline for 1–2 epochs on small synthetic
data; and the waste simulation with placeholder numbers. Not run: anything needing Ollama, the
real datasets, a GPU, or the recipe index (its embedding model could not be downloaded in the
test environment).

## Bugs fixed

1. **`perception/train_detector.py` crashed after training finished.** Current Ultralytics
   (8.4) saves a relative `project="runs/detect"` under `runs/detect/runs/detect/...`, so the
   hard-coded `runs/detect/<model>/weights/best.pt` was not found and no results JSON or
   `weights/detector.pt` was written. The script now passes an absolute project path and reads the
   folder Ultralytics really used. Curves are in `runs/detect/<model>/results.png` as the guide says.
2. **`agents/guardrails.py` matched ingredients by substring.** "eggplant" passed as in stock when
   only "egg" was, and an ingredient with no food word (for example "2 cups") always passed. Matching
   now compares whole words in singular form (tomatoes → tomato, berries → berry, chillies → chili).
   Partial-word matches no longer count, so the inventory check is stricter there; word order
   no longer matters ("chicken, boneless breast" matches "chicken breast"). The allergen check
   is unchanged. Describe the rule in the paper as whole-word matching.
3. **`app.py`:** `use_container_width` is deprecated in current Streamlit and replaced by
   `width="stretch"`. The Scan tab now shows a message, instead of a traceback, while
   `weights/detector.pt` does not exist yet.
4. **`requirements.txt`:** added `openpyxl` (needed by `prepare_rsl.py` to read the avocado
   `.xlsx`), and raised Streamlit to `>=1.50` for the `width` argument.

## Files added

- `.gitignore` — keeps `.venv`, the database, logs, weights and datasets out of `git add .`
- `setup_mac.sh` — one-time setup on macOS (environment, libraries, Ollama models, git, health check)
- `check_setup.py` — health check: the guide's "done when" tests for Phases 2 and 4
- `notebooks/FoodVision_Training_Colab.ipynb` — Phase 3 training on Colab
- `DATASETS.md` — what to download and where to put it

## Things to know (not changed)

- Each detector run overwrites `weights/detector.pt`. The notebook trains YOLOv8s first and
  YOLOv8n second, so the app ends up with YOLOv8n, and keeps a named copy of each.
- Several detections of the same item in one photo become one inventory row with quantity 1
  (`upsert` merges by name). Counting them would need a small change in the inventory agent.
- Expiry is stored as a whole date, so fused days left are rounded: the Phase 2 test avocado
  fuses to 1.6 days and is stored as 2.
- `train_freshness.py` prints the **test** MAE and suggests it for `RSL_MAE`; the guide and
  `eval_shelf_life.py` use the **validation** MAE. Use the validation value.
- `data/shelf_life.json` still holds starter values until you run `data/build_shelf_life.py`
  on the FoodKeeper file (see `DATASETS.md`).

## Meal-plan JSON fix (14 Nov 2026)

`check_setup.py` failed "Daily check through LangGraph" with `problems: []`: llama3.1:8b's replies
did not parse as JSON (for example a bare list of recipes, or a comment or trailing comma), so every
attempt became an empty plan, and the empty problem list gave the model nothing to correct.

| File | What changed |
| --- | --- |
| `agents/llm.py` | `json_mode()` asks Ollama for output constrained to a meal-plan JSON schema (OpenAI: JSON mode); `parse_plan()` also accepts a bare list, a `Recipes` key, code fences and one recipe on its own. |
| `agents/graph.py` | The recipe agent uses JSON mode and the new parser; a parse failure is fed back to the model as a problem and logged in `logs/events.jsonl` as `plan_parse_error` with the start of the reply. |
| `agents/guardrails.py` | An empty plan now reports "plan contains no recipes" instead of an empty problem list. Pass/fail rules unchanged. |
| `evaluation/eval_plans.py` | Baseline B2 uses the same parser and plain JSON mode, so it is not penalised for formatting alone. |

For the paper: the planner uses schema-constrained JSON output (Ollama structured outputs). Re-run
`eval_plans.py` for all three modes after this change; earlier numbers counted unparseable replies as invalid plans.

## Live video (14 Nov 2026)

| File | What changed |
| --- | --- |
| `perception/live.py` (new) | `LiveDetector`: YOLO on every camera frame (Apple GPU `mps` when available), freshness CNN batched and reused between frames by IoU, a 20-frame sliding window so only items seen in >= 60% of frames count as "in view" (with a count). LLaVA is asked once per low-confidence item when items are added, not per frame. `python -m perception.live` is a stand-alone viewer that can `--save` an annotated video. |
| `app.py` | New first tab "🎥 Live": camera stream with boxes and freshness, and a button that adds the items in view to the inventory and runs the planner. The photo tab is unchanged. |
| `agents/graph.py` | New event `live` (inventory -> recipe -> notify) that takes detections already made by the live loop. |
| `perception/vision.py` | `FreshnessModel` can run on a device and on a batch of crops; results are the same. |
| `config.py` | `LIVE_*` settings (device, image size, freshness interval, window, share). |

For the paper: describe the sliding-window stabilisation and report the FPS shown in the app on your Mac.

## Auto update and voice (14 Nov 2026)

| File | What changed |
| --- | --- |
| `perception/live.py` | `AutoAdder`: an item steadily in view for 1.5 s is added to the inventory by itself; later only when more of it are seen or it looks worse. Counts never go down on their own. |
| `agents/background.py` (new) | Recipe planning on a background thread with its own database connection, so the video keeps running. |
| `utils/voice.py` (new) | Spoken feedback with the built-in voice (macOS `say`, Windows System.Speech, Linux espeak), on its own thread, no repeats within a minute. |
| `app.py` | Live tab: "Auto-add items" and "Auto-plan recipes" switches (plans 5 s after new items arrive), "Read the recipes aloud"; inventory, alerts, report and plan update while the camera runs; voice switch and "Stop speaking" in the sidebar. "Add items in view" is instant (no language model). |
| `agents/graph.py` | `live` event = inventory only. |
| `config.py` | `AUTO_ADD_SECONDS`, `AUTO_FORGET_SECONDS`, `AUTO_PLAN_DELAY`, `VOICE_NAME`, `VOICE_RATE`. |

## Live video memory leak fixed (14 Nov 2026)

`st.image` stores every frame on the server until the page's run ends; the live loop never ends, so
each frame stayed in memory (measured: 400 frames -> 400 files, 412 MB). On the Mac at ~15 FPS this
filled memory, then the disk as swap, and the FPS fell to 0.3. `app.py` now sends each frame as an
inline JPEG (measured: 400 frames -> 0 files kept) and clears any leftover media every 10 s.

## Faster, visible auto-planning (14 Nov 2026)

Auto-plan was working (logs: plans at 02:10 and 02:26) but took 2-2.5 minutes each on the MacBook Air,
so it looked broken. Now: the status line shows "planning recipes… N s" or "next recipe plan in m:ss",
the voice says "Planning recipes.", and the plan is read out when ready. The planner asks for 2 short
recipes (max 6 ingredients, 4 steps) and gets 3 reference recipes (was 5, ingredients cut to 10) to
cut tokens; minimum gap between automatic plans 120 s (was 180 s). For the paper: re-run
`eval_plans.py` after this prompt change.

## Memory and speed (14 Nov 2026)

- Live tab: choice of live detector; default "fast (YOLOv8n)": on the test video 10.1 FPS vs 4.3 FPS for
  YOLOv8s on the same CPU, same mAP50 on your test set (0.814 vs 0.806), lower mAP50-95 (0.607 vs 0.656),
  and it sometimes mislabels (e.g. potato as sweet potato). Only one detector is kept in memory.
- Llama: context window 2048 tokens (`OLLAMA_NUM_CTX`) and at most 700 generated tokens (`OLLAMA_NUM_PREDICT`).
- Apple-GPU cache released every 10 s while the camera runs.
- Sidebar "System": app memory, Mac free memory, free disk, what Ollama has loaded.
For the paper: report which detector the live demo used and the FPS shown.

## Full accuracy restored, freshness only where trained (14 Nov 2026)

- Live detector default back to YOLOv8s at 640 px (its training size), all boxes kept (max_det 300).
  YOLOv8n stays available as an option.
- The freshness CNN (trained on Kaggle fresh/rotten fruit) is now applied only to fruit and vegetables
  (`config.FRESHNESS_ITEMS`). Packaged/animal products (milk, egg, butter, meat…) get the FoodKeeper shelf
  life only and a grey "shelf life" box: this removes false "spoiled" alarms and saves compute.
- `RSL_MAE` set to the validation MAE 2.39 days (was the placeholder 1.0), as the guide asks.
For the paper: state the freshness scope, and re-run eval_shelf_life / the simulation with RSL_MAE 2.39.


## React web app (14 Nov 2026)

New interface replacing Streamlit for daily use: `python -m web.server`, then http://localhost:8000.

| File | What it does |
| --- | --- |
| `web/server.py` (new) | Starlette server (already installed with Streamlit, nothing new to install). One background thread owns the camera, detector, auto-add and auto-planning; one WebSocket sends each frame (JPEG + its boxes) and events (voice lines, items added, plan ready). Only the newest frame is kept: memory measured flat at 1.3 GB over 2.5 minutes. JSON API for inventory, recipes, chat, photo upload, settings, system status. |
| `web/frontend/` (new) | React 18 + Vite + Tailwind source: Live, Inventory, Recipes, Assistant, Insights, Settings. Boxes and labels are drawn by the browser. |
| `web/dist/` (new) | The built app the server serves. |
| `perception/live.py` | `process(frame, draw=False)` returns detections without drawing on the frame. |
| `memory/inventory.py` | `set_fresh()` to correct an item's freshness by hand (expiry re-estimated). |
| `utils/logger.py` | A full disk no longer stops the app when the log cannot be written. |
| `config.py` | `CAMERA_SOURCE` (`FV_CAMERA`) to replay a video file for testing. |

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
