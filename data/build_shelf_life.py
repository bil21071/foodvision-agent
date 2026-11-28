"""Fill data/shelf_life.json from the official USDA FoodKeeper data (no copying by hand).

1. Download ONE of these in your browser (the server blocks scripts):
     https://catalog.data.gov/dataset/fsis-foodkeeper-data  ->  "FoodKeeper Data - English" (EXCEL or JSON)
   Save it as data/FoodKeeper-Data.xls  or  data/foodkeeper.json
2. See which FoodKeeper products match each of your classes:
     python data/build_shelf_life.py --source data/FoodKeeper-Data.xls --list
3. If a class matched the wrong product, put the right product ID in data/foodkeeper_map.json,
   e.g. {"milk": 123}, and run again without --list. It writes data/shelf_life.json.

Rule used (state it in the paper): refrigerator storage time from the FoodKeeper "Refrigerate" fields
(falling back to "DOP_Refrigerate", i.e. from date of purchase); weeks x 7, months x 30 days;
a range min-max is replaced by its midpoint. Classes with no refrigerator value keep the category default.
"""
import argparse, json, re
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
TO_DAYS = {"day": 1, "days": 1, "week": 7, "weeks": 7, "month": 30, "months": 30, "year": 365, "years": 365}
# your detector classes -> words to search for in FoodKeeper product names (edit to match your classes)
QUERIES = {
    "milk": ["milk"], "yogurt": ["yogurt"], "cheese": ["cheese", "hard"], "eggs": ["eggs", "in shell"],
    "butter": ["butter"], "bread": ["bread"], "tomato": ["tomato"], "lettuce": ["lettuce"],
    "spinach": ["spinach"], "broccoli": ["broccoli"], "cucumber": ["cucumber"], "carrot": ["carrot"],
    "capsicum": ["pepper"], "apple": ["apple"], "banana": ["banana"], "orange": ["orange"], "grapes": ["grape"],
    "strawberry": ["berries"], "chicken": ["chicken"], "beef": ["beef"], "fish": ["fish"], "prawn": ["shrimp"],
    "tofu": ["tofu"], "leftovers": ["leftover"], "juice": ["juice"], "mushroom": ["mushroom"], "lime": ["lime"],
    "chili": ["pepper"], "avocado": ["avocado"],
    # local items rarely appear in FoodKeeper: map to the closest product and say so in the paper
    "kangkung": ["greens"], "tauhu": ["tofu"], "tempeh": ["tofu"],
}


def load_products(src: Path) -> list[dict]:
    """Return a list of product dicts from the FoodKeeper Excel or JSON."""
    if src.suffix.lower() in {".xls", ".xlsx"}:
        import pandas as pd
        df = pd.read_excel(src, sheet_name="Product")          # needs: pip install xlrd   (for .xls)
        return df.to_dict("records")
    raw = json.load(open(src, encoding="utf-8-sig"))
    sheets = raw.get("sheets", raw) if isinstance(raw, dict) else raw
    sheet = next((s for s in sheets if str(s.get("name", "")).lower() == "product"), None)
    rows = sheet["data"] if sheet else sheets
    out = []
    for r in rows:                                              # rows are dicts, or lists of one-key dicts
        if isinstance(r, list):
            d = {}
            for cell in r:
                d.update(cell)
            out.append(d)
        else:
            out.append(r)
    return out


def to_days(lo, hi, metric):
    m = str(metric or "").strip().lower()
    if m not in TO_DAYS or lo in (None, "") or str(lo) == "nan":
        return None
    lo = float(lo); hi = float(hi) if hi not in (None, "") and str(hi) != "nan" else lo
    return round((lo + hi) / 2 * TO_DAYS[m], 1)


def fridge_days(p):
    for pre in ("Refrigerate", "DOP_Refrigerate"):
        d = to_days(p.get(f"{pre}_Min"), p.get(f"{pre}_Max"), p.get(f"{pre}_Metric"))
        if d is not None:
            return d, f"{pre}: {p.get(f'{pre}_Min')}-{p.get(f'{pre}_Max')} {p.get(f'{pre}_Metric')}"
    return None, f"no fridge value (Refrigerate_Metric = {p.get('Refrigerate_Metric')!r})"


def full_name(p):
    sub = p.get("Name_subtitle")
    return f"{p.get('Name', '')}" + (f" ({sub})" if sub and str(sub) != "nan" else "")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", required=True); ap.add_argument("--list", action="store_true")
    ap.add_argument("--map", default=str(HERE / "foodkeeper_map.json"))
    ap.add_argument("--out", default=str(HERE / "shelf_life.json"))
    a = ap.parse_args()
    products = load_products(Path(a.source))
    by_id = {int(p["ID"]): p for p in products if str(p.get("ID", "")).strip() not in ("", "nan")}
    pinned = json.load(open(a.map)) if Path(a.map).exists() else {}
    kb = json.load(open(a.out if Path(a.out).exists() else HERE / "shelf_life.json"))
    report = []
    for cls, words in QUERIES.items():
        cands = [p for p in products if all(w in full_name(p).lower() for w in words)]
        cands.sort(key=lambda p: (fridge_days(p)[0] is None, len(full_name(p))))   # usable + shortest name first
        chosen = by_id.get(int(pinned[cls])) if cls in pinned else (cands[0] if cands else None)
        if a.list:
            print(f"\n{cls}:  searched {words}")
            for p in cands[:8]:
                d, why = fridge_days(p)
                print(f"   ID {p.get('ID'):>4}  {full_name(p)[:60]:60s} -> {d} days  [{why}]")
            if not cands:
                print("   no match: change QUERIES or pin an ID in foodkeeper_map.json")
            continue
        if chosen is None:
            report.append((cls, None, "no match", "kept category default")); continue
        d, why = fridge_days(chosen)
        if d is None:
            report.append((cls, chosen.get("ID"), full_name(chosen), why + " -> kept category default")); continue
        kb["items"][cls] = d
        report.append((cls, chosen.get("ID"), full_name(chosen), f"{d} days  [{why}]"))
    if a.list:
        return
    kb["_note"] = (f"Refrigerator storage times from USDA FSIS FoodKeeper data (data.gov dataset usda-fsis-006), "
                   f"accessed {date.today().isoformat()}; range midpoint, weeks x 7, months x 30 days.")
    json.dump(kb, open(a.out, "w"), indent=2)
    print(f"{'class':12s} {'ID':>5}  FoodKeeper product -> value")
    for cls, pid, name, val in report:
        print(f"{cls:12s} {str(pid):>5}  {str(name)[:50]:50s} -> {val}")
    print(f"\nWrote {a.out}. Put this table in an appendix or your notes, and cite FoodKeeper with today's date.")


if __name__ == "__main__":
    main()
