"""Guardrails for generated plans (Algorithm 1, line 9).

A plan passes only if (a) every ingredient is in the inventory or is a pantry staple,
(b) it contains none of the user's allergens, and (c) it uses at least one urgent item.
"""
import re
import config


_UNITS = (r"\b(g|kg|ml|l|cup|cups|tbsp|tsp|pcs|piece|pieces|slice|slices|fresh|chopped|sliced|diced|"
          r"large|small|medium|ripe|of|a|an|the)\b")
_ALIASES = {"chilli": "chili", "chilly": "chili", "chilie": "chili", "chily": "chili", "chile": "chili"}


def _stem(w: str) -> str:
    """Singular form of one word: tomatoes -> tomato, berries -> berry, eggs -> egg."""
    if len(w) > 4 and w.endswith("ies"):
        w = w[:-3] + "y"
    elif len(w) > 4 and w.endswith(("oes", "ches", "shes", "sses", "xes")):
        w = w[:-2]
    elif len(w) > 3 and w.endswith("s") and not w.endswith(("ss", "us")):
        w = w[:-1]
    return _ALIASES.get(w, w)


def _norm(s: str) -> str:
    s = re.sub(r"[^a-z ]", " ", s.lower())
    s = re.sub(_UNITS, " ", s)
    return " ".join(_stem(w) for w in s.split())


def _matches(ing: str, names: list[str]) -> bool:
    """True if the ingredient names one of `names`. Whole words are compared, so 'eggplant' does
    not pass because 'egg' is in stock, and an ingredient with no food word in it never passes."""
    n = set(_norm(ing).split())
    if not n:
        return False
    for x in names:
        t = set(_norm(x).split())
        if t and (t <= n or n <= t):
            return True
    return False


def check_recipe(recipe: dict, inventory_names: list[str], urgent_names: list[str],
                 allergies: list[str], staples=config.PANTRY_STAPLES) -> list[str]:
    problems = []
    ings = recipe.get("ingredients", [])
    if not ings:
        problems.append("no ingredients listed")
    for ing in ings:
        if not (_matches(ing, inventory_names) or _matches(ing, staples)):
            problems.append(f"not in inventory: {ing}")          # hallucinated / missing ingredient
    text = " ".join(ings + [recipe.get("title", "")] + recipe.get("steps", [])).lower()
    for a in allergies:
        for kw in config.ALLERGEN_KEYWORDS.get(a, [a]):
            if re.search(rf"\b{re.escape(kw)}", text):
                problems.append(f"allergen ({a}): {kw}"); break
    if urgent_names and not any(_matches(i, urgent_names) for i in ings):
        problems.append("uses no urgent item")
    return problems


def check_plan(plan: dict, inventory_names, urgent_names, allergies) -> dict:
    per = [check_recipe(r, inventory_names, urgent_names, allergies) for r in plan.get("recipes", [])]
    probs = [p for ps in per for p in ps]
    if not per:
        probs = ["plan contains no recipes"]
    return {"ok": bool(plan.get("recipes")) and not probs, "problems": probs,
            "allergen_violation": any(p.startswith("allergen") for p in probs),
            "hallucinated_ingredient": any(p.startswith("not in inventory") for p in probs),
            "uses_urgent": any("uses no urgent item" not in ps for ps in per) if per else False}
