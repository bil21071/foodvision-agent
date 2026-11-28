"""Plan-quality and agent-efficiency evaluation (Table B metrics).

Generates N random inventories, runs the planner, and measures:
  % plans using >=1 urgent item, inventory-validity (no hallucinated ingredients),
  allergen-violation rate, overall validity, latency (s), tokens per plan.

  python -m evaluation.eval_plans --n 50 --mode full            # proposed
  python -m evaluation.eval_plans --n 50 --mode full --no_guardrail
  python -m evaluation.eval_plans --n 50 --mode llm_only        # baseline B2
"""
import argparse, json, os, random, tempfile, time
from datetime import date, timedelta
from pathlib import Path

import config
from agents.guardrails import check_plan
from agents.llm import get_chat_model, json_mode, parse_plan, token_usage

POOL = ["milk", "eggs", "bread", "tomato", "lettuce", "spinach", "cucumber", "carrot", "banana",
        "apple", "chicken", "fish", "tofu", "yogurt", "mushroom", "broccoli", "prawn", "cheese",
        "capsicum", "lime", "leftovers", "beef"]
ALLERGY_SETS = [[], [], ["dairy"], ["shellfish"], ["peanut"], ["egg"], ["gluten"], ["fish", "shellfish"]]


def random_case(rng):
    names = rng.sample(POOL, rng.randint(6, 12))
    return {"names": names, "allergies": rng.choice(ALLERGY_SETS),
            "fresh": {n: rng.choice(["fresh", "fresh", "aging", "spoiled"]) for n in names},
            "days": {n: rng.randint(-0, 7) for n in names}}


def llm_only_plan(llm, case):
    """B2: a chatbot given a typed ingredient list - no expiry, freshness, retrieval or guardrail."""
    prompt = (f"I have: {', '.join(case['names'])}. I am allergic to: {', '.join(case['allergies']) or 'nothing'}. "
              'Suggest 2 recipes. Reply with JSON only: {"recipes":[{"title":"...","ingredients":["..."],"steps":["..."]}]}')
    # same JSON mode and parser as the proposed system, so B2 is not penalised for formatting
    t0 = time.perf_counter(); ai = json_mode(llm, schema=None).invoke(prompt); dt = time.perf_counter() - t0
    plan, _ = parse_plan(ai.content)
    return plan, dt, token_usage(ai), 1


def full_plan(case, use_guardrail, llm):
    os.environ["FV_DB"] = tempfile.mktemp(suffix=".db")
    from memory.inventory import Inventory
    from agents.graph import FoodVisionAgents
    today = date(2026, 11, 8)
    inv = Inventory(os.environ["FV_DB"])
    for n in case["names"]:   # backdate so the requested days-left holds
        inv.upsert({"name": n, "fresh_label": case["fresh"][n],
                    "fresh_score": {"fresh": 0.95, "aging": 0.5, "spoiled": 0.1}[case["fresh"][n]],
                    "printed_expiry": (today + timedelta(days=case["days"][n])).isoformat()}, today)
    ag = FoodVisionAgents(inv, vision=object(), llm=llm, use_guardrail=use_guardrail)
    out = ag.run_event("tick", user={"allergies": case["allergies"]}, today=today)
    return out.get("plan", {"recipes": []}), out["latency_s"], out.get("tokens", 0), out.get("attempts", 1), \
        [u["name"] for u in out.get("urgent", [])]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=50); ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--mode", choices=["full", "llm_only"], default="full")
    ap.add_argument("--no_guardrail", action="store_true")
    a = ap.parse_args()
    rng, llm, rows = random.Random(a.seed), get_chat_model(), []
    for k in range(a.n):
        case = random_case(rng)
        # Food marked visually spoiled or already past its estimated expiry must not count as
        # eligible inventory / urgent items for recipe evaluation.
        eligible = [n for n in case["names"] if case["fresh"][n] != "spoiled" and case["days"][n] >= 0]
        urgent_truth = sorted(eligible, key=lambda n: case["days"][n])[:config.TOP_K_URGENT]
        if a.mode == "llm_only":
            plan, dt, tok, att = llm_only_plan(llm, case); urg = urgent_truth
        else:
            plan, dt, tok, att, urg = full_plan(case, not a.no_guardrail, llm)
        # every system is scored against the SAME safety and stock constraints
        chk = check_plan(plan, eligible, urgent_truth, case["allergies"])
        rows.append({"case": k, "latency_s": dt, "tokens": tok, "attempts": att,
                     "no_plan": not plan.get("recipes"), **chk})
        print(k, chk["ok"], chk["problems"][:3])
    n = len(rows)
    summary = {
        "mode": a.mode + ("_noguard" if a.no_guardrail else ""), "n": n, "model": config.LLM_MODEL,
        "pct_plans_using_urgent": 100 * sum(r["uses_urgent"] for r in rows) / n,
        "inventory_validity_pct": 100 * sum(not r["hallucinated_ingredient"] for r in rows) / n,
        "allergen_violation_pct": 100 * sum(r["allergen_violation"] for r in rows) / n,
        "no_plan_pct": 100 * sum(r["no_plan"] for r in rows) / n,     # nothing shown (rejected by the guardrail, or nothing eligible)
        "overall_valid_pct": 100 * sum(r["ok"] for r in rows) / n,
        "mean_latency_s": sum(r["latency_s"] for r in rows) / n,
        "mean_tokens": sum(r["tokens"] for r in rows) / n,
        "mean_attempts": sum(r["attempts"] for r in rows) / n,
    }
    Path("results").mkdir(exist_ok=True)
    json.dump({"summary": summary, "rows": rows}, open(f"results/plans_{summary['mode']}.json", "w"), indent=2, default=str)
    print(json.dumps(summary, indent=2))
    print("Use overall_valid_pct/100 as --valid_full / --valid_noguard / --valid_llm in evaluation.simulate")


if __name__ == "__main__":
    main()
