"""Memory layer: SQLite inventory + shelf-life knowledge base + use-first priority.

Schema (report this in the paper as the knowledge representation):
  inventory(id, name, category, qty, added_on, fresh_score, fresh_label,
            est_expiry, status, source)
  events(id, item_id, event, ts, qty)   -- cooked | discarded | expired | added
"""
import json, math, sqlite3
from datetime import date, timedelta

import config

CATEGORY_OF = {  # minimal name -> category map; extend for your classes
    "milk": "dairy", "yogurt": "dairy", "cheese": "dairy", "butter": "dairy", "eggs": "dairy",
    "bread": "bakery", "tomato": "vegetable", "cucumber": "vegetable", "carrot": "vegetable",
    "capsicum": "vegetable", "broccoli": "vegetable", "mushroom": "vegetable", "chili": "vegetable",
    "lettuce": "leafy_greens", "spinach": "leafy_greens", "apple": "fruit", "banana": "fruit",
    "orange": "fruit", "grapes": "fruit", "strawberry": "fruit", "lime": "fruit",
    "chicken": "meat", "beef": "meat", "fish": "seafood", "prawn": "seafood",
    "tofu": "other", "leftovers": "cooked", "juice": "beverage",
}


def fresh_score_from_probs(probs: dict) -> float:
    """f in [0,1]: 1 = fully fresh. Aging counts as half fresh."""
    return float(probs.get("fresh", 0.0) + 0.5 * probs.get("aging", 0.0))


def fuse_days(d_rule: float, r_vis: float, base_days: float) -> tuple[float, float]:
    """Inverse-variance fusion of the knowledge-based estimate and the visual regression.
    Returns (fused days left, weight on the visual estimate)."""
    s_kb = max(1e-6, config.KB_REL_SPREAD * base_days)
    s_vis = max(1e-6, config.RSL_MAE)
    w = s_kb ** 2 / (s_kb ** 2 + s_vis ** 2)
    return w * r_vis + (1 - w) * d_rule, w


def priority(days_left: float, fresh_score: float,
             alpha=config.ALPHA, beta=config.BETA, tau=config.TAU) -> float:
    """P_i = alpha * exp(-d_i / tau) + beta * (1 - f_i)."""
    d = max(0.0, float(days_left))
    return alpha * math.exp(-d / tau) + beta * (1.0 - float(fresh_score))


class ShelfLifeKB:
    def __init__(self, path=config.SHELF_LIFE_PATH):
        with open(path, encoding="utf-8") as f:
            kb = json.load(f)
        self.items, self.cats, self.default = kb["items"], kb["categories"], kb["default"]

    def days(self, name: str, category: str | None = None) -> float:
        n = name.lower().strip()
        if n in self.items:
            return self.items[n]
        if n.endswith("s") and n[:-1] in self.items:
            return self.items[n[:-1]]
        cat = category or CATEGORY_OF.get(n)
        return self.cats.get(cat, self.default)


class Inventory:
    def __init__(self, db_path=config.DB_PATH, kb: ShelfLifeKB | None = None):
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.kb = kb or ShelfLifeKB()
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS inventory(
            id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, category TEXT,
            qty REAL DEFAULT 1, added_on TEXT, fresh_score REAL DEFAULT 1.0,
            fresh_label TEXT DEFAULT 'fresh', est_expiry TEXT,
            status TEXT DEFAULT 'active', source TEXT);
        CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY AUTOINCREMENT, item_id INTEGER, name TEXT,
            event TEXT, ts TEXT, qty REAL);""")
        self.conn.commit()

    # ---------- expiry estimation (shelf-life KB adjusted by observed freshness)
    def estimate_expiry(self, name, category, fresh_label, added_on: date,
                        printed_expiry: str | None = None, days_left_vis: float | None = None) -> date:
        """Equation (1): printed date > fused (learned + rule) > rule only."""
        if printed_expiry:                       # VLM read a date on the package
            try:
                return date.fromisoformat(printed_expiry)
            except ValueError:
                pass
        base = self.kb.days(name, category)
        d_rule = base * config.FRESHNESS_LIFE_FACTOR.get(fresh_label, 1.0)
        if days_left_vis is not None and name.lower().strip() in config.RSL_CATEGORIES:
            d, _ = fuse_days(d_rule, max(0.0, float(days_left_vis)), base)
        else:
            d = d_rule
        return added_on + timedelta(days=round(d))

    # ---------- CRUD
    def upsert(self, item: dict, today: date | None = None) -> int:
        """item: {name, category?, qty?, fresh_label?, fresh_score?, printed_expiry?, source?}"""
        today = today or date.today()
        name = item["name"].lower().strip()
        cat = item.get("category") or CATEGORY_OF.get(name, "other")
        label = item.get("fresh_label", "fresh")
        score = float(item.get("fresh_score", 1.0))
        row = self.conn.execute(
            "SELECT * FROM inventory WHERE name=? AND status='active' ORDER BY added_on LIMIT 1",
            (name,)).fetchone()
        if row:  # re-observed item: keep the earliest expiry and worst freshness seen
            new_exp = self.estimate_expiry(name, cat, label, today, item.get("printed_expiry"),
                                           item.get("days_left_vis"))
            exp = min(new_exp, date.fromisoformat(row["est_expiry"]))
            self.conn.execute(
                "UPDATE inventory SET qty=?, fresh_score=?, fresh_label=?, est_expiry=? WHERE id=?",
                (item.get("qty", row["qty"]), min(score, row["fresh_score"]),
                 label if score < row["fresh_score"] else row["fresh_label"], exp.isoformat(), row["id"]))
            self.conn.commit()
            return row["id"]
        exp = self.estimate_expiry(name, cat, label, today, item.get("printed_expiry"), item.get("days_left_vis"))
        cur = self.conn.execute(
            "INSERT INTO inventory(name,category,qty,added_on,fresh_score,fresh_label,est_expiry,source)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (name, cat, item.get("qty", 1), today.isoformat(), score, label, exp.isoformat(),
             item.get("source", "manual")))
        self._log(cur.lastrowid, name, "added", today, item.get("qty", 1))
        self.conn.commit()
        return cur.lastrowid

    def active(self, today: date | None = None) -> list[dict]:
        today = today or date.today()
        rows = self.conn.execute("SELECT * FROM inventory WHERE status='active'").fetchall()
        out = []
        for r in rows:
            d = dict(r)
            d["days_left"] = (date.fromisoformat(d["est_expiry"]) - today).days
            d["priority"] = round(priority(d["days_left"], d["fresh_score"]), 4)
            out.append(d)
        return sorted(out, key=lambda x: -x["priority"])

    def urgent(self, k=config.TOP_K_URGENT, today=None) -> list[dict]:
        return self.active(today)[:k]

    def mark(self, item_id: int, event: str, qty: float | None = None, today=None):
        """event: 'cooked' | 'discarded'. Removes the item when qty reaches 0."""
        today = today or date.today()
        row = self.conn.execute("SELECT * FROM inventory WHERE id=?", (item_id,)).fetchone()
        if not row:
            return
        used = row["qty"] if qty is None else qty
        left = max(0.0, row["qty"] - used)
        status = "active" if left > 0 else event
        self.conn.execute("UPDATE inventory SET qty=?, status=? WHERE id=?", (left, status, item_id))
        self._log(item_id, row["name"], event, today, used)
        self.conn.commit()

    def set_fresh(self, item_id: int, label: str = "fresh", today=None):
        """Correct an item's freshness by hand (e.g. a wrong 'spoiled'); expiry is estimated again."""
        today = today or date.today()
        row = self.conn.execute("SELECT * FROM inventory WHERE id=?", (item_id,)).fetchone()
        if not row:
            return
        score = {"fresh": 1.0, "aging": 0.5, "spoiled": 0.0}.get(label, 1.0)
        exp = self.estimate_expiry(row["name"], row["category"], label, today)
        self.conn.execute("UPDATE inventory SET fresh_label=?, fresh_score=?, est_expiry=? WHERE id=?",
                          (label, score, exp.isoformat(), item_id))
        self.conn.commit()

    def expire_overdue(self, today=None) -> list[str]:
        """Items past estimated expiry are logged as wasted."""
        today = today or date.today()
        gone = []
        for r in self.active(today):
            if r["days_left"] < 0:
                self.conn.execute("UPDATE inventory SET status='expired' WHERE id=?", (r["id"],))
                self._log(r["id"], r["name"], "expired", today, r["qty"])
                gone.append(r["name"])
        self.conn.commit()
        return gone

    def waste_report(self, since: date) -> dict:
        rows = self.conn.execute(
            "SELECT event, COUNT(*) n, SUM(qty) q FROM events WHERE ts>=? GROUP BY event",
            (since.isoformat(),)).fetchall()
        return {r["event"]: {"count": r["n"], "qty": r["q"]} for r in rows}

    def _log(self, item_id, name, event, day, qty):
        self.conn.execute("INSERT INTO events(item_id,name,event,ts,qty) VALUES(?,?,?,?,?)",
                          (item_id, name, event, day.isoformat(), qty))
