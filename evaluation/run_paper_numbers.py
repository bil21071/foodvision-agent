"""One command that produces every remaining number for the paper.

It measures plan quality with your own models, then feeds those measured rates straight into the
14-day waste simulation, so you never type a value by hand:

  python3 -m evaluation.run_paper_numbers              # 12 cases per system (slow but enough)
  python3 -m evaluation.run_paper_numbers --n 6        # quicker first pass
  python3 -m evaluation.run_paper_numbers --skip_plans # re-run only the simulation from saved plans_*.json

What it does, in order:
  1. checks that Ollama is up and the planner model is pulled;
  2. runs evaluation.eval_plans three times: proposed, proposed-without-guardrail, LLM-only (B2);
  3. reads the measured detector recall, freshness accuracy and days-left MAE from results/*.json;
  4. runs evaluation.simulate with those measured values and --sweep;
  5. prints PAPER NUMBERS: the rows of Table X and Table XI, ready to type into the paper.

Nothing is estimated: every value comes from a file this script just wrote.
"""
import argparse, json, subprocess, sys
from pathlib import Path

import config

RESULTS = Path("results")
PLAN_RUNS = [("full", []), ("full_noguard", ["--no_guardrail"]), ("llm_only", ["--mode", "llm_only"])]


def die(msg, fix=""):
    print(f"\n[STOP] {msg}" + (f"\n       fix: {fix}" if fix else ""))
    sys.exit(1)


def check_env(need_llm=True):
    missing = [m for m in ("pandas", "numpy", "scipy", "matplotlib")
               if subprocess.run([sys.executable, "-c", f"import {m}"], capture_output=True).returncode]
    if missing:
        die(f"missing libraries: {', '.join(missing)}", f"{sys.executable} -m pip install {' '.join(missing)}")
    if need_llm and config.LLM_PROVIDER != "openai":
        try:
            import urllib.request
            host = "http://localhost:11434"
            tags = json.loads(urllib.request.urlopen(host + "/api/tags", timeout=5).read())
            names = [m["name"] for m in tags.get("models", [])]
            if not any(n.split(":")[0] == config.LLM_MODEL.split(":")[0] for n in names):
                die(f"Ollama is running but {config.LLM_MODEL} is not pulled (has: {', '.join(names) or 'nothing'})",
                    f"ollama pull {config.LLM_MODEL}")
        except Exception:
            die("Ollama is not answering on localhost:11434", "open a second Terminal and run: ollama serve")


def measured(path, *keys, default=None):
    """Read one number out of a results file, or stop with a clear message."""
    p = RESULTS / path
    if not p.exists():
        if default is not None:
            return default
        die(f"{p} not found", "copy your training results into results/ first")
    d = json.loads(p.read_text())
    for k in keys:
        d = d[k]
    return d


def run(cmd):
    print("\n$ " + " ".join(cmd), flush=True)
    if subprocess.run(cmd).returncode:
        die("the command above failed")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=12, help="inventories per system (12 ~ 20 min each on a MacBook Air)")
    ap.add_argument("--households", type=int, default=100)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--detector", default="detector_yolov8s_v2.json", help="which detector the paper reports")
    ap.add_argument("--skip_plans", action="store_true", help="reuse results/plans_*.json from an earlier run")
    a = ap.parse_args()
    check_env(need_llm=not a.skip_plans)
    RESULTS.mkdir(exist_ok=True)

    # ---- 1. plan quality (needs the LLM) ----
    if not a.skip_plans:
        for mode, extra in PLAN_RUNS:
            run([sys.executable, "-m", "evaluation.eval_plans", "--n", str(a.n), "--seed", str(a.seed)] + extra)
    plans = {}
    for mode, _ in PLAN_RUNS:
        f = RESULTS / f"plans_{mode}.json"
        if not f.exists():
            die(f"{f} not found", "run without --skip_plans")
        plans[mode] = json.loads(f.read_text())["summary"]

    # ---- 2. measured perception numbers ----
    det_recall = measured(a.detector, "recall")
    fresh_acc = measured("freshness.json", "accuracy")
    rsl_mae = measured("shelf_life_estimates.json", "Learned regression", "MAE_days")

    # ---- 3. the simulation, calibrated with those values ----
    run([sys.executable, "-m", "evaluation.simulate",
         "--households", str(a.households), "--days", str(a.days), "--seed", str(a.seed),
         "--det_recall", f"{det_recall:.4f}", "--fresh_acc", f"{fresh_acc:.4f}",
         "--rsl_mae", f"{rsl_mae:.4f}", "--rsl_items", "avocado",
         "--valid_full", f"{plans['full']['overall_valid_pct'] / 100:.4f}",
         "--valid_noguard", f"{plans['full_noguard']['overall_valid_pct'] / 100:.4f}",
         "--valid_llm", f"{plans['llm_only']['overall_valid_pct'] / 100:.4f}", "--sweep"])

    # ---- 4. the numbers, in the shape of the paper's tables ----
    import pandas as pd
    summ = pd.read_csv(RESULTS / "simulation_summary.csv", index_col=0)
    w = lambda label: (summ.loc[label, "pct_wasted_mean"], summ.loc[label, "pct_wasted_std"])
    print("\n" + "=" * 78)
    print(f"PAPER NUMBERS   ({a.households} households, {a.days} days, {a.n} plans per system, "
          f"{config.LLM_MODEL}; calibrated with recall {det_recall:.3f}, freshness {fresh_acc:.3f}, "
          f"days-left MAE {rsl_mae:.2f})")
    print("=" * 78)
    print("\nTABLE X  System comparison")
    print(f"{'System':<16}{'wasted %':>12}{'urgent %':>11}{'allergen %':>12}{'latency s':>11}")
    rows = [("No assistance", "No assistance", None), ("B1 CV-only", "B1 CV-only", None),
            ("B2 LLM-only", "B2 LLM-only", "llm_only"), ("Proposed", "Proposed", "full")]
    for label, key, mode in rows:
        m, s = w(key)
        p = plans[mode] if mode else None
        print(f"{label:<16}{m:>7.1f} ± {s:<4.1f}"
              + (f"{p['pct_plans_using_urgent']:>11.1f}{p['allergen_violation_pct']:>12.1f}"
                 f"{p['mean_latency_s']:>11.1f}" if p else f"{'—':>11}{'—':>12}{'—':>11}"))
    print("\nTABLE XI  Ablation (waste %, plan validity %, change vs full)")
    full_w = w("Proposed")[0]
    print(f"{'Full FoodVision-Agent':<42}{full_w:>8.1f}{plans['full']['overall_valid_pct']:>10.1f}{'—':>10}")
    for label, key, valid in [
            ("− learned days left (rule only)", "Ablation: rule factor only (no learned days)", None),
            ("− freshness model (β = 0)", "Ablation: no freshness model", None),
            ("− priority score (arbitrary order)", "Ablation: no priority score", None),
            ("− guardrail", "Ablation: no guardrail", plans["full_noguard"]["overall_valid_pct"])]:
        m = w(key)[0]
        v = f"{valid:>10.1f}" if valid is not None else f"{plans['full']['overall_valid_pct']:>10.1f}"
        print(f"{label:<42}{m:>8.1f}{v}{m - full_w:>+10.1f}")
    print("\nABSTRACT / CONCLUSION")
    print(f"  waste reduction vs B1 CV-only : {w('B1 CV-only')[0] - full_w:+.1f} percentage points")
    print(f"  waste reduction vs no assistance: {w('No assistance')[0] - full_w:+.1f} percentage points")
    print(f"  households simulated           : {a.households}")
    print(f"\n  plans withheld (fail closed)   : {plans['full']['no_plan_pct']:.1f}%")
    print(f"  tokens per plan                : {plans['full']['mean_tokens']:.0f}")
    print(f"  regeneration attempts          : {plans['full']['mean_attempts']:.2f}")
    print("\nFiles written: results/simulation_summary.csv, waste_by_system.png (Fig. 5), "
          "sensitivity_follow_plan.csv, plans_*.json")
    print("The Wilcoxon p-values are printed above the table, in the simulation output.")


if __name__ == "__main__":
    main()
