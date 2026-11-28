# FoodVision-Agent — Full Reproduction Guide

Agentic computer-vision + generative-AI framework for household food management and waste reduction
(CT098-3-M, Option B). Four layers: **Interface** (Streamlit) → **Perception** (YOLOv8, EfficientNet-B0
freshness CNN, LLaVA/GPT-4o fallback) → **Memory** (SQLite inventory + FoodKeeper shelf life, Chroma recipe
index) → **Agents** (LangGraph orchestrator + Vision, Inventory, Recipe, Notify, Shopping agents).

```
config.py                  all tunable values (α, β, τ, thresholds, allergens)
data/shelf_life.json       starter shelf-life KB  -> replace values with USDA FoodKeeper
perception/train_detector.py   fine-tune YOLOv8 (Table A)
perception/prepare_rsl.py      build days-left labels from the 'Hass' avocado dataset (+ your own daily photos)
perception/train_freshness.py  multi-task EfficientNet-B0: fresh/aging/spoiled + days-left regression
perception/vision.py       run-time pipeline: detector -> freshness -> VLM fallback; B3 zero-shot
memory/inventory.py        SQLite schema, expiry estimation, priority P_i
memory/recipes.py          build/search the RecipeNLG vector index (RAG)
agents/graph.py            LangGraph orchestrator + 5 agents; ReAct chat agent
agents/guardrails.py       inventory / allergen / urgent-item checks
evaluation/eval_vision.py  YOLO vs VLM zero-shot (B3) on the same test images
evaluation/eval_shelf_life.py  prior vs rule vs learned vs fused days-left (MAE)
evaluation/eval_plans.py   plan quality + latency + tokens (proposed, no-guardrail, B2)
evaluation/simulate.py     14-day waste simulation: none, B1, B2, proposed + ablations (Tables B, C)
app.py                     Streamlit interface
```

## 1. Setup
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
# Local, private LLM (recommended):  install Ollama from ollama.com, then
ollama pull llama3.1:8b
ollama pull llava:7b
# OR use OpenAI:  export LLM_PROVIDER=openai LLM_MODEL=gpt-4o-mini VLM_MODEL=gpt-4o OPENAI_API_KEY=...
```

## 2. Data
1. **Detection** – take 150–500 photos of your own fridge/pantry; label 10–20 classes in Roboflow or CVAT;
   optionally merge a public fridge/grocery set from Roboflow Universe. Export **YOLOv8** format
   (70/15/15 split). Class names should match keys in `data/shelf_life.json`.
2. **Freshness** – Kaggle "Fruits fresh and rotten for classification" (rename `rotten` → `spoiled`) plus your
   own daily photos of items ageing for the `aging` class:
   `freshness_data/{train,val,test}/{fresh,aging,spoiled}/`.
3. **Days-left labels (learned shelf life)** – download the 'Hass' Avocado Ripening Photographic Dataset
   (https://data.mendeley.com/datasets/3xd9n945v8, 14,710 daily photos of 478 avocados), then
   `python perception/prepare_rsl.py --excel <sheet>.xlsx --images <folder> --out data/rsl.csv`.
   Optional: photograph 10–20 local items (banana, tomato…) once a day until they spoil and append rows
   `path,days_left,day,total_life,specimen,item,split` to the CSV; add the item to `config.RSL_CATEGORIES`.
4. **Shelf life** – download "FoodKeeper Data - English" (Excel or JSON) in your browser from
   https://catalog.data.gov/dataset/fsis-foodkeeper-data into `data/`, then
   `python data/build_shelf_life.py --source data/FoodKeeper-Data.xls --list` (check matches; pin wrong ones in
   `data/foodkeeper_map.json`) and `python data/build_shelf_life.py --source data/FoodKeeper-Data.xls` (writes the file).
5. **Recipes** – download RecipeNLG (`full_dataset.csv`) and run `python -m memory.recipes --csv full_dataset.csv --limit 5000`.

## 3. Train (Google Colab T4 is enough)
```bash
python perception/train_detector.py --data path/to/data.yaml --model yolov8n.pt
python perception/train_detector.py --data path/to/data.yaml --model yolov8s.pt
python perception/train_freshness.py --root freshness_data --rsl_csv data/rsl.csv --epochs 30
python -m evaluation.eval_shelf_life --rsl_csv data/rsl.csv     # then set config.RSL_MAE
```
Outputs: `results/detector_*.json`, `results/freshness.json`, `results/freshness_confusion.png`,
training curves in `runs/detect/*/results.png`, weights in `weights/`.

## 4. Evaluate
```bash
python -m evaluation.eval_vision --images data/test/images --labels data/test/labels --names path/to/data.yaml
python -m evaluation.eval_plans --n 50 --mode full
python -m evaluation.eval_plans --n 50 --mode full --no_guardrail
python -m evaluation.eval_plans --n 50 --mode llm_only
# plug YOUR measured numbers into the simulation:
python -m evaluation.simulate --households 100 --days 14 --seed 42 \
   --det_recall <recall from detector json> --vlm_recall <0 if fallback not evaluated> \
   --fresh_acc <accuracy from freshness.json> \
   --valid_full <overall_valid_pct/100, full> --valid_noguard <.../100, no_guardrail> \
   --valid_llm <.../100, llm_only> --rsl_mae <val MAE> --rsl_items avocado --sweep
```
Outputs: `results/simulation_summary.csv`, `results/waste_by_system.png`, `results/sensitivity_follow_plan.csv`,
paired Wilcoxon p-values printed to the console. Every number in Tables A–C comes from these files.

## 5. Run the app

**Web app (recommended):**
```bash
source .venv/bin/activate
python -m web.server          # opens http://localhost:8000 by itself; stop with Ctrl + C (never Ctrl + Z)
```
Pages: Live (camera with colour-coded boxes, freshness and shelf life, auto-add, auto-plan), Inventory,
Recipes, Assistant (chat), Insights and Settings (household, voice, system). Voice uses the browser's own
speech: click once on the page so the browser allows it. The React source is in `web/frontend`; the built
files in `web/dist` are what the server serves, so Node.js is only needed to change the interface
(`cd web/frontend && npm install && npm run build`).

**Older Streamlit app** (still works):
```bash
streamlit run app.py
```
The **🎥 Live** tab runs the detector and freshness CNN on the camera stream in real time: switch
"Camera on", hold items in front of the camera, then press "Add items in view…" to add what has been
steadily in view (with counts) to the inventory and get a plan. Camera 0 is the built-in camera; 1 or 2 is
an iPhone (Continuity Camera) or a USB camera. The first time, macOS asks to allow the camera for Terminal.

Stand-alone live viewer, e.g. for recording the demo: `python -m perception.live` (press q to quit),
`python -m perception.live --source 1 --save demo.mp4`.
Record a 2-minute screen capture (scan → inventory → plan → chat) for the presentation video.

## Honest-reporting notes
* The simulation's behavioural parameters (follow rate, forgetting, app abandonment) are assumptions: state them,
  and report the `--sweep` sensitivity table.
* If the proposed system does not beat a baseline on some metric, report that and explain it in the Discussion.
