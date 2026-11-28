"""Append-only JSONL logger: every decision, latency and token count (Section 5.2 step 7)."""
import json, time
from datetime import datetime
from config import LOG_PATH


def log_event(kind: str, **fields):
    rec = {"ts": datetime.now().isoformat(timespec="seconds"), "kind": kind, **fields}
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
    except OSError:          # e.g. disk full: never let logging stop the app
        pass


class Timer:
    """with Timer() as t: ... ; t.seconds"""
    def __enter__(self):
        self.t0 = time.perf_counter(); return self
    def __exit__(self, *exc):
        self.seconds = time.perf_counter() - self.t0
