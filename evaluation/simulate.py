"""14-day household food-waste simulation (Section 6.3) with baselines and ablations.

The simulation is calibrated from YOUR measured component metrics, so the outcome
numbers follow from the models you actually trained:
  --det_recall     detector recall on the test set            (Table A)
  --vlm_recall     extra share of missed items the VLM fallback recovers
  --fresh_acc      freshness classifier accuracy               (Table A)
  --valid_full     plan validity WITH guardrail                (eval_plans.py)
  --valid_noguard  plan validity WITHOUT guardrail             (eval_plans.py, --no_guardrail)
  --valid_llm      plan validity of the LLM-only baseline B2   (eval_plans.py, --mode llm_only)
Behavioural parameters (follow rates, forgetting, app abandonment) are assumptions:
state them in the paper and test their sensitivity with --sweep.

  python -m evaluation.simulate --households 100 --days 14 --seed 42 \
      --det_recall 0.XX --fresh_acc 0.XX --valid_full 0.XX --valid_noguard 0.XX --valid_llm 0.XX \
      --rsl_mae X.X --rsl_items avocado          # add items you trained on; 'all' = upper-bound scenario
"""
import argparse, json, math, random
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pandas as pd

CATALOG = [  # name, true mean shelf-life (days), portions per unit, kg per unit, weekly units per person
    ("milk", 7, 4, 1.0, 0.5), ("eggs", 21, 10, 0.6, 0.5), ("bread", 5, 8, 0.4, 0.5),
    ("tomato", 5, 1, 0.15, 2.0), ("lettuce", 5, 3, 0.3, 0.3), ("spinach", 4, 2, 0.25, 0.5),
    ("cucumber", 5, 2, 0.3, 0.5), ("carrot", 21, 1, 0.1, 1.0), ("banana", 5, 1, 0.12, 2.0),
    ("apple", 21, 1, 0.18, 1.5), ("chicken", 2, 4, 1.0, 0.4), ("fish", 2, 3, 0.5, 0.3),
    ("tofu", 5, 3, 0.3, 0.4), ("yogurt", 10, 4, 0.5, 0.3), ("leftovers", 3, 2, 0.4, 0.5),
    ("mushroom", 5, 2, 0.2, 0.3), ("broccoli", 4, 2, 0.35, 0.4), ("strawberry", 3, 3, 0.25, 0.2),
    ("avocado", 7, 1, 0.2, 0.3),
]
SHELF_DEFAULT = {n: s for n, s, *_ in CATALOG}   # what the shelf-life KB "believes"


@dataclass
class Item:
    name: str
    bought: int
    true_life: float
    portions: int
    kg_per_portion: float
    seen_by_system: bool = True
    left: int = field(init=False)

    def __post_init__(self):
        self.left = self.portions

    def age(self, day): return day - self.bought
    def expired(self, day): return self.age(day) > self.true_life
    def true_fresh(self, day): return max(0.0, 1.0 - self.age(day) / self.true_life)


def visual_label(item, day, acc, rng):
    """Freshness classifier output: correct with prob acc, otherwise a neighbouring class."""
    f = item.true_fresh(day)
    true = "fresh" if f > 0.6 else ("aging" if f > 0.2 else "spoiled")
    if rng.random() < acc:
        return true
    return {"fresh": "aging", "aging": rng.choice(["fresh", "spoiled"]), "spoiled": "aging"}[true]


def priority(d, f, alpha, beta, tau):
    return alpha * math.exp(-max(0, d) / tau) + beta * (1 - f)


def run_household(policy, p, rng):
    size = rng.randint(1, 5)
    items, logged = [], {}
    wasted_items = wasted_portions = 0; wasted_kg = total_items = 0.0
    app_engagement = 1.0                                      # B2 manual-logging engagement
    for day in range(p.days):
        if day % 7 == 0:                                       # weekly shopping trip
            for name, life, por, kg, weekly in CATALOG:
                n = np.random.default_rng(rng.randint(0, 1 << 30)).poisson(weekly * size * p.overbuy)
                for _ in range(n):
                    it = Item(name, day, max(1.0, rng.gauss(life, 0.15 * life)), por, kg / por)
                    if policy in ("b1", "proposed", "no_freshness", "no_rsl", "no_priority", "no_guardrail"):
                        it.seen_by_system = rng.random() < p.det_recall or (
                            policy != "b1" and rng.random() < p.vlm_recall)
                    elif policy == "b2":
                        it.seen_by_system = rng.random() < app_engagement   # typed in by hand
                    else:
                        it.seen_by_system = False
                    items.append(it); total_items += 1
        if policy == "b2":
            app_engagement *= p.abandon                        # logging fatigue
        for _ in range(p.meals_per_day):
            if rng.random() < p.eat_out:
                continue
            avail = [i for i in items if i.left > 0 and not i.expired(day)]
            if not avail:
                break
            # ---- which items does the household choose for this meal?
            chosen = None
            known = [i for i in avail if i.seen_by_system]
            if policy in ("proposed", "no_freshness", "no_rsl", "no_guardrail") and known:
                valid = {"proposed": p.valid_full, "no_freshness": p.valid_full, "no_rsl": p.valid_full,
                         "no_guardrail": p.valid_noguard}[policy]
                if rng.random() < p.follow_plan * valid:
                    use_vis = policy != "no_freshness"
                    use_rsl = policy not in ("no_freshness", "no_rsl")
                    def est_days(i):
                        lab = visual_label(i, day, p.fresh_acc, rng) if use_vis else "fresh"
                        factor = {"fresh": 1.0, "aging": 0.5, "spoiled": 0.0}[lab]
                        rem_default = SHELF_DEFAULT[i.name] - i.age(day)
                        rem = min(rem_default, SHELF_DEFAULT[i.name] * factor) if use_vis else rem_default
                        if use_rsl and p.rsl_mae > 0 and (i.name in p.rsl_items or "all" in p.rsl_items):
                            true_rem = max(0.0, i.true_life - i.age(day))
                            r_vis = max(0.0, true_rem + rng.choice([-1, 1]) * rng.expovariate(1 / p.rsl_mae))  # Laplace error, MAE = rsl_mae
                            s_kb = p.kb_spread * SHELF_DEFAULT[i.name]; wv = s_kb ** 2 / (s_kb ** 2 + p.rsl_mae ** 2)
                            rem = wv * r_vis + (1 - wv) * rem        # Equation (1)
                        f = {"fresh": 1.0, "aging": 0.5, "spoiled": 0.0}[lab] if use_vis else 1.0
                        return rem, f
                    beta = p.beta if use_vis else 0.0
                    scored = sorted(known, key=lambda i: -priority(*est_days(i), 1 - beta, beta, p.tau))
                    chosen = scored[:p.items_per_meal]
            elif policy == "no_priority" and known:
                if rng.random() < p.follow_plan * p.valid_full:
                    chosen = rng.sample(known, min(p.items_per_meal, len(known)))
            elif policy == "b1" and known:                     # fixed shelf-life reminders only
                due = [i for i in known if SHELF_DEFAULT[i.name] - i.age(day) <= 1]
                if due and rng.random() < p.follow_reminder:
                    chosen = due[:p.items_per_meal]
            elif policy == "b2" and known:                     # chatbot: random typed items, no expiry info
                if rng.random() < p.follow_plan * p.valid_llm:
                    chosen = rng.sample(known, min(p.items_per_meal, len(known)))
            if chosen is None:                                 # unaided habit: only what they remember
                visible = [i for i in avail if rng.random() < p.visible]
                chosen = rng.sample(visible, min(p.items_per_meal, len(visible))) if visible else []
            need = max(1, round(size * p.portions_per_meal))   # portions this meal must supply
            for k, i in enumerate(chosen):                     # use the chosen (prioritised) items first
                take = min(i.left, max(1, math.ceil(need / (len(chosen) - k))))
                i.left -= take; need -= take
                if need <= 0:
                    break
            while need > 0:                                    # top up from whatever is remembered
                pool = [i for i in avail if i.left > 0 and rng.random() < p.visible]
                if not pool:
                    break
                i = rng.choice(pool); take = min(i.left, need); i.left -= take; need -= take
        for i in items:                                        # anything past true expiry is wasted
            if i.left > 0 and i.expired(day):
                wasted_items += 1; wasted_portions += i.left; wasted_kg += i.left * i.kg_per_portion
                i.left = 0
    return {"household_size": size, "items_bought": total_items,
            "items_wasted": wasted_items, "pct_items_wasted": 100 * wasted_items / max(1, total_items),
            "kg_wasted": wasted_kg}


POLICIES = ["none", "b1", "b2", "proposed", "no_rsl", "no_freshness", "no_priority", "no_guardrail"]
LABELS = {"none": "No assistance", "b1": "B1 CV-only", "b2": "B2 LLM-only", "proposed": "Proposed",
          "no_rsl": "Ablation: rule factor only (no learned days)", "no_freshness": "Ablation: no freshness model", "no_priority": "Ablation: no priority score",
          "no_guardrail": "Ablation: no guardrail"}


def simulate(p):
    rows = []
    for pol in POLICIES:
        for h in range(p.households):
            rng = random.Random(p.seed * 100003 + h)           # SAME seed per household across policies
            rows.append({"policy": pol, "household": h, **run_household(pol, p, rng)})
    return pd.DataFrame(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--households", type=int, default=100); ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--seed", type=int, default=42)
    # measured component metrics (REPLACE with your results)
    ap.add_argument("--det_recall", type=float, required=True); ap.add_argument("--vlm_recall", type=float, default=0.0)
    ap.add_argument("--fresh_acc", type=float, required=True)
    ap.add_argument("--valid_full", type=float, required=True); ap.add_argument("--valid_noguard", type=float, required=True)
    ap.add_argument("--valid_llm", type=float, required=True)
    # priority parameters (from config / tuning)
    ap.add_argument("--rsl_mae", type=float, default=0.0, help="test MAE (days) of the learned shelf-life head; 0 = not used")
    ap.add_argument("--rsl_items", nargs="*", default=["avocado"], help="items the head was trained on, or 'all' (upper-bound scenario)")
    ap.add_argument("--kb_spread", type=float, default=0.3, help="config.KB_REL_SPREAD")
    ap.add_argument("--beta", type=float, default=0.4); ap.add_argument("--tau", type=float, default=2.0)
    # behavioural assumptions (state and justify; test with --sweep)
    ap.add_argument("--meals_per_day", type=int, default=2); ap.add_argument("--items_per_meal", type=int, default=3)
    ap.add_argument("--eat_out", type=float, default=0.2); ap.add_argument("--visible", type=float, default=0.6)
    ap.add_argument("--follow_plan", type=float, default=0.7); ap.add_argument("--follow_reminder", type=float, default=0.5)
    ap.add_argument("--abandon", type=float, default=0.85); ap.add_argument("--overbuy", type=float, default=1.1)
    ap.add_argument("--portions_per_meal", type=float, default=2.5, help="portions eaten per person per meal")
    ap.add_argument("--sweep", action="store_true", help="sensitivity of results to follow_plan")
    ap.add_argument("--out", default="results")
    p = ap.parse_args()
    Path(p.out).mkdir(exist_ok=True)
    df = simulate(p)
    df.to_csv(Path(p.out) / "simulation_raw.csv", index=False)
    summ = df.groupby("policy").agg(pct_wasted_mean=("pct_items_wasted", "mean"), pct_wasted_std=("pct_items_wasted", "std"),
                                    kg_wasted_mean=("kg_wasted", "mean"), kg_wasted_std=("kg_wasted", "std")).reindex(POLICIES)
    summ.index = [LABELS[i] for i in summ.index]
    summ.to_csv(Path(p.out) / "simulation_summary.csv")
    print(summ.round(2).to_string())
    from scipy import stats
    a = df[df.policy == "proposed"].sort_values("household")["pct_items_wasted"].values
    for b in ["none", "b1", "b2"]:
        bb = df[df.policy == b].sort_values("household")["pct_items_wasted"].values
        t = stats.wilcoxon(a, bb) if np.any(a != bb) else None
        print(f"Proposed vs {LABELS[b]}: paired Wilcoxon p = {t.pvalue:.4g}" if t else f"vs {b}: identical")
    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.bar(range(len(summ)), summ.pct_wasted_mean, yerr=summ.pct_wasted_std, capsize=3, color="#4a7ab5")
    ax.set_xticks(range(len(summ)), [s.replace("Ablation: ", "−").replace(" model", "") for s in summ.index], rotation=25, ha="right", fontsize=8)
    ax.set_ylabel("Items wasted (%)"); ax.set_title(f"{p.days}-day simulation, {p.households} households")
    fig.tight_layout(); fig.savefig(Path(p.out) / "waste_by_system.png", dpi=200)
    if p.sweep:
        res = []
        for fp in [0.3, 0.5, 0.7, 0.9]:
            p.follow_plan = fp; d = simulate(p)
            res.append({"follow_plan": fp, **{LABELS[k]: v for k, v in d.groupby("policy")["pct_items_wasted"].mean().items()}})
        pd.DataFrame(res).to_csv(Path(p.out) / "sensitivity_follow_plan.csv", index=False)
        print(pd.DataFrame(res).round(2).to_string(index=False))
    json.dump(vars(p), open(Path(p.out) / "simulation_params.json", "w"), indent=2)


if __name__ == "__main__":
    main()
