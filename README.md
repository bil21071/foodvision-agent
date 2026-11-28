# 🥗 FoodVision-Agent

**An agentic computer-vision + generative-AI system that sees what's in your fridge, predicts how many days each item has left, and plans meals so less food gets thrown away.**

A camera feed goes through a YOLOv8 detector and an EfficientNet freshness model. The results land in a shelf-life–aware inventory. A **LangGraph multi-agent system** then plans recipes (RAG over RecipeNLG), sends use-it-today alerts and builds shopping lists, with guardrails so spoiled or allergenic food is never recommended.

![Python](https://img.shields.io/badge/Python-3.11-3776AB?logo=python&logoColor=white)
![PyTorch](https://img.shields.io/badge/PyTorch-EE4C2C?logo=pytorch&logoColor=white)
![YOLOv8](https://img.shields.io/badge/Ultralytics-YOLOv8-111F68)
![LangGraph](https://img.shields.io/badge/LangGraph-multi--agent-1C3C3C)
![React](https://img.shields.io/badge/React-18-61DAFB?logo=react&logoColor=black)
![Ollama](https://img.shields.io/badge/LLM-Ollama%20%7C%20OpenAI-black)

---

## ✨ Key results

| Component | Model | Result |
|---|---|---|
| Food detection (v2 dataset) | YOLOv8s, 100 epochs | **mAP50 0.806**, mAP50-95 0.656, precision 0.823, recall 0.856, ~375 FPS |
| Freshness classification | EfficientNet-B0 (multi-task) | **99.1 % accuracy**, macro-F1 0.991 on 2,698 test images |
| Days-left (shelf-life) prediction | Adaptive uncertainty-weighted fusion (novel) | **MAE 2.20 days** vs 4.54 for the FoodKeeper prior (63 held-out avocados) |
| 14-day waste simulation | Full system vs. no assistance (100 households) | Food wasted **5.68 kg → 3.13 kg (−45 %)**; ~20 % → 15 % of food bought |

> The simulation's behaviour parameters (how often people follow the plan, forgetting, app abandonment) are assumptions. A sensitivity sweep is in `results/sensitivity_follow_plan.csv`. Ablations show each part helps: removing the priority score raises waste back to 21 %.

---

## 🏗️ Architecture

```mermaid
flowchart LR
    A[📷 Camera / photo] --> B[Perception<br/>YOLOv8 detector<br/>EfficientNet-B0 freshness<br/>LLaVA / GPT-4o fallback]
    B --> C[Memory<br/>SQLite inventory<br/>USDA FoodKeeper shelf life<br/>Chroma recipe index]
    C --> D[LangGraph orchestrator]
    D --> E1[Vision agent]
    D --> E2[Inventory agent]
    D --> E3[Recipe agent · RAG]
    D --> E4[Notify agent]
    D --> E5[Shopping agent]
    E3 --> G{Guardrails<br/>allergens · inventory ·<br/>spoiled items}
    G -->|pass| H[🖥️ React web app + voice]
    G -->|fail ×3| X[No plan shown<br/>fail-closed]
```

**Four layers**
1. **Perception**: YOLOv8 finds items, EfficientNet-B0 judges freshness and regresses days-left, and a vision-language model (LLaVA locally or GPT-4o) handles anything the detector misses.
2. **Memory**: a SQLite inventory with expiry estimates and a use-first priority score, shelf-life rules from USDA FoodKeeper, and a ChromaDB vector index of RecipeNLG recipes.
3. **Agents**: a LangGraph orchestrator routes work to five agents. A ReAct chat agent answers questions about your kitchen.
4. **Interface**: a React + Tailwind web app streaming live detections over WebSockets, with browser voice output. A legacy Streamlit UI is also included.

**Safety by design:** spoiled or past-date items are never used in recipes; they're flagged "check before eating". A plan that fails the guardrails after 3 retries is withheld instead of shown with a warning.

---

## 🔬 Research contribution: adaptive shelf-life fusion

Simply averaging the FoodKeeper prior with the learned prediction did *worse* than the learned head alone (MAE 2.59 vs 2.26 days). `research/adaptive_fusion.py` instead weights each source per item by visual uncertainty, using classifier confidence and model–rule disagreement. It adds **split-conformal 90 % prediction intervals** and ranks items by the interval's lower bound, so the food most likely to spoil soon is used first. It was evaluated leakage-free: separate tuning, calibration and test specimens, with the test set scored once.

| Method | MAE (days) | RMSE (days) |
|---|---|---|
| FoodKeeper prior | 4.54 | 5.14 |
| Freshness rule | 5.49 | 6.90 |
| Learned head | 2.26 | 3.07 |
| Fixed fusion | 2.59 | 3.55 |
| **Adaptive fusion** | **2.20** | **2.99** |

---

## 🧱 Tech stack

- **Computer vision:** PyTorch, Ultralytics YOLOv8, timm (EfficientNet-B0), OpenCV
- **LLMs / agents:** LangGraph, LangChain, Ollama (Llama 3.1 8B, LLaVA 7B) or OpenAI (GPT-4o-mini, GPT-4o)
- **Retrieval & data:** ChromaDB, SQLite, pandas, scikit-learn, SciPy
- **Backend:** Starlette + Uvicorn, WebSockets
- **Frontend:** React 18, Vite, Tailwind CSS
- **Training:** Google Colab (T4) notebooks in `notebooks/`

---

## 🚀 Quick start

```bash
git clone https://github.com/bil21071/foodvision-agent.git
cd foodvision-agent

python3.11 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Local, private LLMs (default)
ollama pull llama3.1:8b
ollama pull llava:7b
#   …or use OpenAI: see .env.example

python -m web.server        # opens http://localhost:8000
```

> **Model weights** (`weights/*.pt`) are not stored in this repo because of their size. Train them with the Colab notebooks in `notebooks/`, or put the provided weight files in `weights/`.

**Web app pages:** Live (camera with colour-coded boxes, freshness and days-left, auto-add, auto-plan) · Inventory · Recipes · Assistant (chat) · Insights · Settings.

Legacy UI: `streamlit run app.py` · Stand-alone live viewer: `python -m perception.live`

### Configuration

All settings are environment variables (see [`.env.example`](.env.example)); tunable thresholds live in `config.py`.

| Variable | Default | Purpose |
|---|---|---|
| `LLM_PROVIDER` | `ollama` | `ollama` or `openai` |
| `LLM_MODEL` | `llama3.1:8b` | Planning / chat model |
| `VLM_MODEL` | `llava:7b` | Vision-language fallback |
| `OPENAI_API_KEY` | – | Only needed for OpenAI |
| `FV_DEVICE` | `auto` | `mps` (Apple GPU), `cuda` or `cpu` |
| `FV_CAMERA` | webcam | Video file path for testing |

---

## 📁 Project structure

```
foodvision-agent/
├── agents/        LangGraph orchestrator, 5 agents, ReAct chat, guardrails, background planner
├── perception/    detector & freshness training, run-time vision pipeline, live viewer
├── memory/        SQLite inventory + expiry/priority, RecipeNLG vector index (RAG)
├── research/      adaptive shelf-life fusion (conformal intervals)
├── evaluation/    vision, shelf-life, plan-quality and 14-day waste-simulation benchmarks
├── data/          shelf-life knowledge base, FoodKeeper builder
├── web/           Starlette server + React/Vite frontend (web/frontend), built UI (web/dist)
├── notebooks/     Colab training notebooks
├── results/       metrics JSON/CSV and plots behind every reported number
├── tests/         unit tests
├── docs/          full reproduction guide
├── app.py         legacy Streamlit app
└── config.py      all tunable values
```

---

## 📊 Reproducing the results

Every number above comes from files in `results/`. The full pipeline (datasets, training, evaluation and simulation commands) is in **[docs/REPRODUCE.md](docs/REPRODUCE.md)**. Dataset sources are in [DATASETS.md](DATASETS.md).

```bash
python -m unittest tests.test_adaptive_fusion     # run the tests
```

---

## ⚠️ Limitations & next steps

- No held-out test set from a real home fridge yet. The v2 dataset adds 73 own-fridge photos to training only.
- Some classes are weak (e.g. beef, mAP50-95 0.26) and need more labelled data.
- Days-left prediction is trained on avocados. Other produce uses the FoodKeeper prior plus the freshness rule.
- Next: own-fridge test set, YOLO26 comparison, edge deployment (Raspberry Pi), mobile capture.

---

## 👤 Author

**Bilal Zubairi**, AI / ML & Full-Stack Engineer · Kuala Lumpur, Malaysia
[LinkedIn](https://www.linkedin.com/in/<your-profile>) · [Email](mailto:<your-email>)
