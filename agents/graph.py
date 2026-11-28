"""Agent layer: LangGraph orchestrator + Vision, Inventory, Recipe, Notify and Shopping agents.

Two entry points:
  * run_event(...)  -- the closed-loop pipeline (Algorithm 1). The Orchestrator node keeps a
    task queue in the shared state and routes to one specialist agent at a time; every agent
    returns control to the Orchestrator, which decides what runs next or ends the episode.
  * build_chat_agent() -- a ReAct agent (reason -> call tool -> observe) for free-form user
    questions such as "what can I cook tonight without dairy?".
"""
import json, re, time
from datetime import date
from typing import Any, TypedDict

from langgraph.graph import StateGraph, END

import config
from memory.inventory import Inventory
from memory import recipes as recipe_store
from agents.guardrails import check_plan
from agents.llm import get_chat_model, json_mode, parse_plan, token_usage
from utils.logger import log_event

ROUTES = {  # event -> ordered agent plan the orchestrator works through
    "photo": ["vision", "inventory", "recipe", "notify"],
    "tick": ["inventory", "recipe", "notify", "shopping"],     # daily check
    "feedback": ["inventory"],                                  # cooked / discarded
    "live": ["inventory"],                                      # items from the live video, already detected (instant)
}


def eligible_food(row: dict) -> bool:
    """May this item be suggested in a recipe? Not if it is flagged spoiled or past its estimated expiry.
    A screening rule for recommendations only; it does not certify that other food is safe to eat."""
    return str(row.get("fresh_label", "fresh")).lower() not in ("spoiled", "rotten") and row.get("days_left", 0) >= 0


class FVState(TypedDict, total=False):
    event: str
    today: str
    image: Any
    detections: list
    feedback: dict
    user: dict
    queue: list
    next: str
    urgent: list
    plan: dict
    plan_check: dict
    attempts: int
    notifications: list
    shopping_list: list
    trace: list
    tokens: int


class FoodVisionAgents:
    def __init__(self, inventory: Inventory | None = None, vision=None, llm=None,
                 use_priority=True, use_guardrail=True):
        self.inv = inventory or Inventory()
        self.vision = vision            # perception.vision.VisionPipeline (lazy if None)
        self.llm = llm or get_chat_model()
        self.planner = json_mode(self.llm)   # same model, answering in JSON (recipe agent only)
        self.use_priority, self.use_guardrail = use_priority, use_guardrail   # ablation switches
        self.graph = self._build()

    # ------------------------------------------------------------ orchestrator
    def orchestrator(self, s: FVState) -> FVState:
        queue = list(s.get("queue") or ROUTES.get(s["event"], []))
        if s.get("trace"):              # first visit: queue built; later visits: pop finished task
            queue = queue[1:] if queue else queue
        nxt = queue[0] if queue else END
        return {"queue": queue, "next": nxt, "trace": (s.get("trace") or []) + [f"orchestrator->{nxt}"]}

    # ------------------------------------------------------------ specialists
    def vision_agent(self, s: FVState) -> FVState:
        if self.vision is None:
            from perception.vision import VisionPipeline
            self.vision = VisionPipeline()
        t0 = time.perf_counter()
        dets = self.vision.detect(s["image"])
        log_event("vision", n=len(dets), seconds=time.perf_counter() - t0)
        return {"detections": dets, "trace": s["trace"] + ["vision"]}

    def inventory_agent(self, s: FVState) -> FVState:
        today = date.fromisoformat(s["today"])
        for d in s.get("detections") or []:
            self.inv.upsert(d, today)
        fb = s.get("feedback")
        if fb:
            self.inv.mark(fb["item_id"], fb["event"], fb.get("qty"), today)
            log_event("feedback", **fb)
        wasted = self.inv.expire_overdue(today)
        if self.use_priority:
            urgent = self.inv.urgent(config.TOP_K_URGENT, today)
        else:                           # ablation: no priority score -> arbitrary order
            urgent = sorted(self.inv.active(today), key=lambda r: r["id"])[:config.TOP_K_URGENT]
        return {"urgent": urgent, "trace": s["trace"] + [f"inventory(wasted={wasted})"],
                "detections": []}

    def _ask_llm(self, urgent, inventory, retrieved, user, problems) -> tuple[dict, int, str | None]:
        sys = ("You are a household meal planner whose goal is to stop food being wasted. "
               "Plan 2 short recipes (at most 6 ingredients and 4 short steps each). Each recipe MUST use at least one URGENT item, should use the most "
               "urgent items first, and may use ONLY items from the INVENTORY plus basic pantry staples "
               f"({', '.join(config.PANTRY_STAPLES)}). Never use the user's allergens. "
               'Reply with JSON only: {"recipes":[{"title":"...","uses_urgent":["..."],'
               '"ingredients":["..."],"steps":["..."]}]}')
        msg = {
            "URGENT (most urgent first)": [f"{u['name']} (days left {u['days_left']}, freshness {u['fresh_label']})" for u in urgent],
            "INVENTORY": sorted({r["name"] for r in inventory}),
            "USER": {"diet": user.get("diet", "none"), "allergies": user.get("allergies", []),
                     "household_size": user.get("household_size", 2)},
            "REFERENCE RECIPES (adapt, do not copy blindly)": [
                {"title": r["title"], "ingredients": ", ".join(str(r["ingredients"]).split(", ")[:10])} for r in retrieved],
        }
        if problems:
            msg["YOUR PREVIOUS PLAN WAS REJECTED BECAUSE"] = problems
        ai = self.planner.invoke([("system", sys), ("human", json.dumps(msg, indent=1))])
        plan, err = parse_plan(ai.content)
        if err:
            log_event("plan_parse_error", error=err, reply=ai.content[:500])
        return plan, token_usage(ai), err

    def recipe_agent(self, s: FVState) -> FVState:
        today = date.fromisoformat(s["today"])
        inventory_all, user = self.inv.active(today), s.get("user") or {}
        # Do not recommend food flagged spoiled or already past its estimated expiry.
        # This is a conservative screening rule, NOT proof that the remaining food is safe.
        inventory = [r for r in inventory_all if eligible_food(r)]
        urgent = [r for r in (s.get("urgent") or []) if eligible_food(r)]
        if not urgent:
            return {"plan": {"recipes": []},
                    "plan_check": {"ok": False, "no_eligible": True, "problems": ["No eligible urgent food available"]},
                    "trace": s["trace"] + ["recipe(skip: no eligible items)"]}
        retrieved = recipe_store.search([u["name"] for u in urgent], k=3)
        inv_names, urg_names = [r["name"] for r in inventory], [u["name"] for u in urgent]
        problems, tokens, attempts, t0 = [], 0, 0, time.perf_counter()
        while True:                                            # generate -> check -> regenerate
            attempts += 1
            plan, tk, err = self._ask_llm(urgent, inventory, retrieved, user, problems)
            tokens += tk
            chk = check_plan(plan, inv_names, urg_names, user.get("allergies", []))
            if err:                                            # say why, so the next attempt can fix it
                chk["problems"] = [f"{err}; reply with the JSON object only"] + chk["problems"]
            if chk["ok"] or not self.use_guardrail or attempts >= config.MAX_REGENERATIONS:
                break
            problems = chk["problems"]
        log_event("plan", attempts=attempts, tokens=tokens, seconds=time.perf_counter() - t0, **chk)
        # Fail closed: after MAX_REGENERATIONS a rejected plan is not shown to the user
        # (the original code returned the invalid plan with only a warning).
        if self.use_guardrail and not chk["ok"]:
            plan = {"recipes": [], "rejected": True}
        return {"plan": plan, "plan_check": chk, "attempts": attempts,
                "tokens": (s.get("tokens") or 0) + tokens,
                "trace": s["trace"] + [f"recipe(attempts={attempts}, ok={chk['ok']})"]}

    def notify_agent(self, s: FVState) -> FVState:
        notes = []
        urgent = s.get("urgent") or []
        today_items = [u["name"] for u in urgent if 0 <= u["days_left"] <= config.URGENT_DAYS and eligible_food(u)]
        if today_items:
            notes.append("Use today: " + ", ".join(today_items))
        discard = [u["name"] for u in urgent if not eligible_food(u)]
        if discard:
            notes.append("Check before eating (looks spoiled or past its date): " + ", ".join(discard))
        for r in (s.get("plan") or {}).get("recipes", []):
            notes.append(f"Suggested: {r.get('title')} (uses {', '.join(r.get('uses_urgent', []))})")
        chk = s.get("plan_check") or {}
        if chk.get("no_eligible"):
            notes.append("No recipe recommended: nothing eligible to cook with yet.")
        elif chk and not chk["ok"] and self.use_guardrail:
            notes.append("No recipe recommended: inventory/allergen checks did not pass.")
        return {"notifications": notes, "trace": s["trace"] + [f"notify({len(notes)})"]}

    def shopping_agent(self, s: FVState) -> FVState:
        today = date.fromisoformat(s["today"])
        stock = {r["name"] for r in self.inv.active(today)}
        wanted = (s.get("user") or {}).get("staples", ["milk", "eggs", "bread", "tomato", "rice"])
        rep = self.inv.waste_report(today.replace(day=1))
        lst = [w for w in wanted if w not in stock]            # never re-buy what is stocked
        return {"shopping_list": lst, "trace": s["trace"] + [f"shopping({len(lst)}; waste={rep.get('expired', {})})"]}

    # ------------------------------------------------------------ graph
    def _build(self):
        g = StateGraph(FVState)
        g.add_node("orchestrator", self.orchestrator)
        agents = {"vision": self.vision_agent, "inventory": self.inventory_agent,
                  "recipe": self.recipe_agent, "notify": self.notify_agent, "shopping": self.shopping_agent}
        for name, fn in agents.items():
            g.add_node(name, fn)
            g.add_edge(name, "orchestrator")
        g.set_entry_point("orchestrator")
        g.add_conditional_edges("orchestrator", lambda s: s["next"], {**{k: k for k in agents}, END: END})
        return g.compile()

    def run_event(self, event: str, user: dict | None = None, image=None, feedback=None,
                  today: date | None = None, detections: list | None = None) -> FVState:
        t0 = time.perf_counter()
        out = self.graph.invoke({"event": event, "image": image, "feedback": feedback, "user": user or {},
                                 "detections": detections or [],
                                 "today": (today or date.today()).isoformat(), "trace": [], "tokens": 0},
                                {"recursion_limit": 40})
        out["latency_s"] = round(time.perf_counter() - t0, 3)
        log_event("episode", event=event, latency_s=out["latency_s"], tokens=out.get("tokens", 0),
                  trace=out.get("trace"))
        return out


# ---------------------------------------------------------------- ReAct chat agent
def build_chat_agent(agents: FoodVisionAgents, user: dict):
    from langchain_core.tools import tool
    from langgraph.prebuilt import create_react_agent

    @tool
    def get_inventory() -> str:
        """List every item currently stored, with days left and priority."""
        return json.dumps([{k: r[k] for k in ("id", "name", "qty", "days_left", "fresh_label", "priority")}
                           for r in agents.inv.active()])

    @tool
    def get_urgent_items(k: int = 5) -> str:
        """Return the k items that should be used first."""
        return json.dumps([{k_: r[k_] for k_ in ("id", "name", "days_left", "fresh_label")} for r in agents.inv.urgent(k)])

    @tool
    def search_recipes(ingredients: list[str]) -> str:
        """Find reference recipes that use the given ingredients."""
        return json.dumps(recipe_store.search(ingredients, k=3))

    @tool
    def mark_item(item_id: int, event: str) -> str:
        """Record that an item was 'cooked' or 'discarded'."""
        agents.inv.mark(item_id, event); return "ok"

    prompt = (f"You help a household reduce food waste. User profile: {json.dumps(user)}. "
              "Always check the inventory with tools before suggesting food; prefer urgent items; "
              "never suggest the user's allergens or items they do not have (except pantry staples).")
    return create_react_agent(agents.llm, [get_inventory, get_urgent_items, search_recipes, mark_item], prompt=prompt)
