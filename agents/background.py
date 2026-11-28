"""Runs recipe planning on a background thread, so the live video keeps going while Llama thinks.

The worker has its own Inventory connection (same database file), so it never shares a SQLite
connection with the video loop."""
import time
from concurrent.futures import ThreadPoolExecutor


class BackgroundPlanner:
    def __init__(self, llm):
        self.llm, self.pool, self.future, self.started = llm, ThreadPoolExecutor(max_workers=1), None, 0.0

    def busy(self) -> bool:
        return self.future is not None and not self.future.done()

    def submit(self, user: dict, today) -> bool:
        if self.busy():
            return False

        def job():
            from memory.inventory import Inventory
            from agents.graph import FoodVisionAgents
            return FoodVisionAgents(Inventory(), vision=object(), llm=self.llm).run_event("tick", user=user, today=today)
        self.future, self.started = self.pool.submit(job), time.time()
        return True

    def elapsed(self) -> int:
        return int(time.time() - self.started) if self.busy() else 0

    def poll(self):
        """The finished plan once (then None), or None while running / idle."""
        if self.future is not None and self.future.done():
            f, self.future = self.future, None
            try:
                return f.result()
            except Exception as e:                      # e.g. Ollama not running
                return {"error": f"{type(e).__name__}: {e}"}
        return None
