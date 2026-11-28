"""Quick health check for FoodVision-Agent. Run it from the project folder:

    python check_setup.py            # memory + guardrail + LLM + one full daily check
    python check_setup.py --no-llm   # only the parts that need no Ollama / OpenAI

It uses a throw-away database, so your real inventory (foodvision.db) is not touched.
Each line ends with PASS, FAIL or SKIP; the script exits with code 1 if anything failed.
"""
import argparse, os, sys, tempfile, time
from datetime import date
from pathlib import Path

os.environ["FV_DB"] = str(Path(tempfile.mkdtemp()) / "check.db")     # must be set before importing config
import config

ap = argparse.ArgumentParser()
ap.add_argument("--no-llm", action="store_true", help="skip the checks that call the language model")
a = ap.parse_args()
results = []


def report(name, status, detail=""):
    results.append(status)
    print(f"[{status}] {name}" + (f"  -  {detail}" if detail else ""))


# ---- Phase 2: memory layer (the guide's "test it by hand")
from memory.inventory import Inventory
inv = Inventory(os.environ["FV_DB"]); t = date.today()
inv.upsert({"name": "milk", "fresh_label": "fresh", "fresh_score": 0.95}, t)
inv.upsert({"name": "banana", "fresh_label": "aging", "fresh_score": 0.5}, t)
inv.upsert({"name": "avocado", "fresh_label": "aging", "fresh_score": 0.5, "days_left_vis": 1.2}, t)
rows = inv.active(t); order = [r["name"] for r in rows]
for r in rows:
    print(f"      {r['name']:8s} days left {r['days_left']:>2}  priority {r['priority']}")
report("Memory: aging banana and avocado rank above fresh milk", "PASS" if order[-1] == "milk" else "FAIL", " > ".join(order))
from memory.inventory import fuse_days
avo = next(r for r in rows if r["name"] == "avocado")
base = inv.kb.days("avocado"); rule = base * config.FRESHNESS_LIFE_FACTOR["aging"]
fused, w = fuse_days(rule, 1.2, base)
report("Memory: avocado expiry uses the learned 1.2 days (Equation 1)",
       "PASS" if (1.2 <= fused < rule and avo["days_left"] == round(fused)) else "FAIL",
       f"rule {rule:.2f} d, learned 1.20 d, fused {fused:.2f} d (w = {w:.2f}) -> stored as {avo['days_left']} d")

# ---- Phase 4 step D: guardrail (prawn pasta for a user with a shellfish allergy)
from agents.guardrails import check_plan
bad = {"recipes": [{"title": "Prawn pasta", "uses_urgent": ["banana"],
                    "ingredients": ["200g prawns", "pasta", "garlic"], "steps": ["boil pasta", "fry prawns"]}]}
chk = check_plan(bad, order, ["banana", "avocado"], ["shellfish"])
report("Guardrail: rejects prawn pasta for a shellfish allergy",
       "PASS" if (not chk["ok"] and chk["allergen_violation"] and chk["hallucinated_ingredient"]) else "FAIL",
       "; ".join(chk["problems"]))
good = {"recipes": [{"title": "Banana milkshake", "uses_urgent": ["banana"],
                     "ingredients": ["2 bananas", "1 cup milk", "sugar"], "steps": ["blend"]}]}
report("Guardrail: accepts a banana milkshake", "PASS" if check_plan(good, order, ["banana"], ["shellfish"])["ok"] else "FAIL")

# ---- Trained weights and recipe index (optional until you have trained / indexed)
for label, path, how in [("Detector weights", config.DETECTOR_WEIGHTS, "train on Colab, copy detector.pt into weights/"),
                         ("Freshness weights", config.FRESHNESS_WEIGHTS, "train on Colab, copy freshness.pt into weights/"),
                         ("Recipe index", config.CHROMA_DIR, "python -m memory.recipes --csv full_dataset.csv --limit 5000")]:
    report(label, "PASS" if Path(path).exists() else "SKIP", "" if Path(path).exists() else f"not there yet: {how}")

# ---- Phase 4 steps A and F: LLM connection, then one daily check through LangGraph
if a.no_llm:
    report("LLM connection", "SKIP", "--no-llm"); report("Daily check through LangGraph", "SKIP", "--no-llm")
else:
    try:
        from agents.llm import get_chat_model
        t0 = time.perf_counter(); llm = get_chat_model()
        ans = llm.invoke("Name one dish with tomato and egg. Answer in five words or fewer.").content.strip()
        report(f"LLM connection ({config.LLM_PROVIDER}: {config.LLM_MODEL})", "PASS", f"{ans[:60]!r} in {time.perf_counter() - t0:.1f} s")
        from agents.graph import FoodVisionAgents
        out = FoodVisionAgents(inv, vision=object(), llm=llm).run_event("tick", user={"allergies": ["shellfish"]}, today=t)
        print("      trace:", " | ".join(out["trace"]))
        for n in out.get("notifications", []):
            print("      note :", n)
        chk = out.get("plan_check", {})
        report("Daily check through LangGraph: plan passes the guardrail", "PASS" if chk.get("ok") else "FAIL",
               f"{out.get('attempts')} attempt(s), {out['latency_s']} s" + ("" if chk.get("ok") else f"; problems: {chk.get('problems')}"))
    except Exception as e:
        hint = "  Is Ollama running, and did you pull the model (ollama pull llama3.1:8b)?" if config.LLM_PROVIDER == "ollama" else ""
        report("LLM connection / daily check", "FAIL", f"{type(e).__name__}: {str(e)[:200]}{hint}")

failed = results.count("FAIL")
print(f"\n{results.count('PASS')} passed, {failed} failed, {results.count('SKIP')} skipped.")
sys.exit(1 if failed else 0)
