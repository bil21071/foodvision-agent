"""FoodVision web app: Python server for the React interface (replaces the Streamlit app).

    python -m web.server            # then open http://localhost:8000 (opens by itself)
    python -m web.server --port 8080 --no-browser

One background thread (the Engine) owns the camera, the detector, auto-add and auto-planning, so the system
keeps working whatever the browser does. The browser gets:
  * /ws           one WebSocket: binary messages = video frames (+ the boxes for that frame),
                  text messages = events (voice lines, item added, plan ready) and status once a second.
                  Only the newest frame is ever kept, so memory stays flat however long it runs.
  * /api/...      JSON for inventory, recipes, chat, photo upload, settings and system status.
  * /             the built React app (web/dist).
Stop it with Ctrl + C (not Ctrl + Z, which only pauses it and keeps the camera busy).
"""
import argparse, asyncio, json, struct, tempfile, threading, time, webbrowser
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import cv2
import uvicorn
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

import config
from memory.inventory import Inventory
from agents.graph import FoodVisionAgents, build_chat_agent, eligible_food
from agents.background import BackgroundPlanner
from utils.logger import log_event
from utils.voice import plan_summary, plural, recipe_text

WEB = Path(__file__).resolve().parent
DIST = WEB / "dist"
SETTINGS_PATH = WEB / "settings.json"
FRAME_WIDTH = config.LIVE_DISPLAY_WIDTH

DEFAULT_SETTINGS = {
    "camera_on": True, "camera_index": 0, "detector": next(iter(config.LIVE_DETECTORS)),
    "auto_add": True, "auto_plan": True, "voice": True,
    "profile": {"household_size": 2, "diet": "none", "allergies": [],
                "staples": ["milk", "eggs", "bread", "rice", "tomato"]},
}


def jsonable(x):
    return json.loads(json.dumps(x, default=str))


class Engine:
    def __init__(self):
        self.settings = self._load_settings()
        self.agents = FoodVisionAgents(Inventory())                       # camera thread's connection
        self.api = FoodVisionAgents(Inventory(), llm=self.agents.llm)      # API threads' connection
        self.api_lock = threading.Lock()
        self.planner = BackgroundPlanner(self.agents.llm)
        self.live = None
        self.live_key = None
        self.frame = None                       # newest {"seq", "header", "jpeg"}: nothing older is kept
        self.seq = 0
        self.events, self.event_id = [], 0
        self.ev_lock = threading.Lock()
        self.plan = None                        # newest plan result
        self.plan_due, self.last_plan_t = None, 0.0
        self.spoken_urgent: list[str] = []
        self.camera_error = None
        self.fps, self.device = 0.0, "-"
        self.stable: list[dict] = []
        self.stop = threading.Event()
        self.auto = None
        self.thread = threading.Thread(target=self._run, daemon=True, name="engine")

    # ------------------------------------------------------------------ settings
    def _load_settings(self):
        s = json.loads(json.dumps(DEFAULT_SETTINGS))
        try:
            saved = json.loads(SETTINGS_PATH.read_text())
            s.update({k: v for k, v in saved.items() if k in s and k != "profile"})
            s["profile"].update(saved.get("profile", {}))
        except (OSError, ValueError):
            pass
        if s["detector"] not in config.LIVE_DETECTORS:
            s["detector"] = next(iter(config.LIVE_DETECTORS))
        s["camera_on"] = True                       # the camera starts on by itself
        return s

    def update_settings(self, patch: dict):
        for k, v in patch.items():
            if k == "profile" and isinstance(v, dict):
                self.settings["profile"].update(v)
            elif k in self.settings:
                self.settings[k] = v
        try:
            SETTINGS_PATH.write_text(json.dumps(self.settings, indent=1))
        except OSError:
            pass
        return self.settings

    # ------------------------------------------------------------------ events
    def emit(self, etype: str, **data):
        with self.ev_lock:
            self.event_id += 1
            self.events.append({"id": self.event_id, "type": etype, "ts": time.time(), **jsonable(data)})
            del self.events[:-200]

    def say(self, text: str):
        self.emit("say", text=text)

    def events_after(self, last_id: int):
        with self.ev_lock:
            return [e for e in self.events if e["id"] > last_id]

    # ------------------------------------------------------------------ helpers
    def detectors(self):
        return {k: str(v) for k, v in config.LIVE_DETECTORS.items() if Path(v).exists()} or \
            {"default": str(config.DETECTOR_WEIGHTS)}

    def _live(self):
        from perception.live import LiveDetector, AutoAdder
        avail = self.detectors()
        key = self.settings["detector"] if self.settings["detector"] in avail else next(iter(avail))
        if self.live is None or self.live_key != key:
            self.live = None                                    # free the old model first
            self.live, self.live_key = LiveDetector(weights=avail[key]), key
            self.device = self.live.device
        if self.auto is None:
            self.auto = AutoAdder()
        return self.live

    def urgent_names(self, inv):
        return [r["name"] for r in inv.active(date.today()) if r["days_left"] <= config.URGENT_DAYS and eligible_food(r)]

    def announce_urgent(self, inv):
        names = self.urgent_names(inv)
        if names and set(names) != set(self.spoken_urgent):
            self.say("Use today: " + " and ".join(n.replace("_", " ") for n in names))
        self.spoken_urgent = names

    def schedule_plan(self, now=None):
        now = now or time.time()
        if not self.plan_due:
            self.plan_due = max(now + config.AUTO_PLAN_DELAY, self.last_plan_t + config.AUTO_PLAN_MIN_GAP)

    def start_plan(self) -> bool:
        if self.planner.submit(self.settings["profile"], date.today()):
            self.last_plan_t, self.plan_due = time.time(), None
            self.emit("plan_started")
            self.say("Planning recipes.")
            return True
        return False

    def plan_status(self):
        if self.planner.busy():
            return {"state": "planning", "elapsed": self.planner.elapsed()}
        if self.settings["auto_plan"] and self.plan_due:
            return {"state": "scheduled", "in": max(0, int(self.plan_due - time.time()))}
        return {"state": "idle"}

    def add_items(self, items, inv_agents):
        inv_agents.run_event("live", user=self.settings["profile"], detections=items, today=date.today())

    # ------------------------------------------------------------------ the loop
    def _run(self):
        from perception.live import open_camera
        cap, cap_index, fails, last_clean = None, None, 0, 0.0
        while not self.stop.is_set():
            try:
                self._poll_plan()
                if self.settings["auto_plan"] and self.plan_due and time.time() >= self.plan_due:
                    self.start_plan()
                if not self.settings["camera_on"]:
                    if cap is not None:
                        cap.release(); cap = None
                    self.fps = 0.0
                    time.sleep(0.1); continue
                live = self._live()
                idx = int(self.settings["camera_index"])
                if cap is None or cap_index != idx:
                    if cap is not None:
                        cap.release()
                    cap, cap_index = open_camera(config.CAMERA_SOURCE or idx), idx
                    if cap is None:
                        self.camera_error = (f"Camera {idx} could not be opened. Close other apps using it (FaceTime, "
                                             "Zoom, Photo Booth, a paused copy of this app) and allow camera access "
                                             "for Terminal in System Settings > Privacy & Security > Camera.")
                        time.sleep(1.0); continue
                    self.camera_error, fails = None, 0
                    live.reset()
                ok, frame = cap.read()
                if not ok:
                    if config.CAMERA_SOURCE and not str(config.CAMERA_SOURCE).isdigit():
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0); continue      # test video: loop it
                    fails += 1
                    if fails in (20, 60):
                        cap.release(); time.sleep(0.5); cap = open_camera(config.CAMERA_SOURCE or idx) or cap
                    if fails > 100:
                        self.camera_error = "The camera stopped sending frames. Another program is probably using it."
                        cap.release(); cap = None; time.sleep(1.0)
                    else:
                        time.sleep(0.03)
                    continue
                fails, self.camera_error = 0, None
                live.imgsz = config.LIVE_IMGSZ_BUSY if self.planner.busy() else config.LIVE_IMGSZ
                _, dets = live.process(frame, draw=False)
                self._publish(frame, dets, live)
                self._auto_add(live)
                if time.time() - last_clean > 10:
                    last_clean = time.time(); live.free_gpu_cache()
            except Exception as e:                      # never let the engine die
                self.camera_error = f"{type(e).__name__}: {e}"
                log_event("engine_error", error=self.camera_error)
                time.sleep(0.5)
        if cap is not None:
            cap.release()

    def _publish(self, frame, dets, live):
        h, w = frame.shape[:2]
        k = min(1.0, FRAME_WIDTH / w)
        if k < 1.0:
            frame = cv2.resize(frame, (round(w * k), round(h * k)), interpolation=cv2.INTER_AREA)
        ok, jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
        if not ok:
            return
        self.stable, self.fps = live.stable_items(), live.fps
        header = {
            "w": frame.shape[1], "h": frame.shape[0], "fps": round(live.fps, 1), "device": live.device,
            "dets": [{"name": d["name"], "conf": d["conf"], "box": [round(v * k) for v in d["box"]],
                      "fresh": d.get("fresh_label"), "score": d.get("fresh_score"),
                      "days": round(d.get("days_left_est", 0), 1)} for d in dets],
            "stable": [{"name": i["name"], "qty": i["qty"], "fresh": i.get("fresh_label"),
                        "days": i.get("days_left_est"), "conf": i["conf"]} for i in self.stable],
        }
        self.seq += 1
        self.frame = {"seq": self.seq, "header": json.dumps(header).encode(), "jpeg": jpg.tobytes()}

    def _auto_add(self, live):
        if not self.settings["auto_add"]:
            return
        changes = self.auto.step(self.stable)
        if not changes:
            return
        try:
            self.add_items([c["item"] for c in changes], self.agents)
        except Exception as e:
            self.emit("error", text=f"Could not save to the inventory ({e}). Is the disk full?")
            self.auto.added.clear(); return
        for c in changes:
            self.say(c["say"])
            self.emit("added", name=c["item"]["name"], qty=c["item"]["qty"], kind=c["kind"],
                      fresh=c["item"].get("fresh_label"))
        self.emit("inventory")
        self.announce_urgent(self.agents.inv)
        if self.settings["auto_plan"] and any(c["kind"] != "more" for c in changes):
            self.schedule_plan()

    def _poll_plan(self):
        res = self.planner.poll()
        if not res:
            return
        self.plan = res
        if res.get("error"):
            self.emit("plan_ready", ok=False, error=res["error"])
            self.say("Recipe planning failed. Is Ollama running?")
        else:
            self.emit("plan_ready", ok=True)
            self.say(plan_summary(res))
            self.emit("inventory")
            self.announce_urgent(self.agents.inv)


engine = Engine()


# ====================================================================== HTTP API
def inventory_payload():
    with engine.api_lock:
        rows = engine.api.inv.active(date.today())
    return [{**{k: r[k] for k in ("id", "name", "category", "qty", "fresh_label", "fresh_score", "days_left",
                                  "priority", "est_expiry", "added_on", "source")},
             "assessed": config.freshness_applies(r["name"]), "eligible": eligible_food(r)} for r in rows]   # camera judges freshness of produce only


async def api_state(request: Request):
    return JSONResponse(jsonable({"settings": engine.settings, "detectors": list(engine.detectors()),
                                  "allergens": list(config.ALLERGEN_KEYWORDS), "model": config.LLM_MODEL}))


async def api_settings(request: Request):
    patch = await request.json()
    return JSONResponse(jsonable(engine.update_settings(patch)))


async def api_inventory(request: Request):
    if request.method == "POST":
        body = await request.json()
        name = str(body.get("name", "")).strip().lower()
        if not name:
            return JSONResponse({"error": "name is required"}, status_code=400)

        def add():
            with engine.api_lock:
                engine.api.inv.upsert({"name": name, "qty": float(body.get("qty", 1)), "source": "manual"}, date.today())
        await run_in_threadpool(add)
        engine.emit("inventory")
    return JSONResponse(jsonable(await run_in_threadpool(inventory_payload)))


async def api_item(request: Request):
    item_id, action = int(request.path_params["id"]), request.path_params["action"]

    def act():
        with engine.api_lock:
            if action in ("cooked", "discarded"):
                engine.api.run_event("feedback", user=engine.settings["profile"],
                                     feedback={"item_id": item_id, "event": action}, today=date.today())
            elif action in ("fresh", "aging", "spoiled"):
                engine.api.inv.set_fresh(item_id, action, date.today())
            else:
                raise ValueError(action)
    try:
        await run_in_threadpool(act)
    except ValueError:
        return JSONResponse({"error": "unknown action"}, status_code=400)
    engine.emit("inventory")
    return JSONResponse(jsonable(await run_in_threadpool(inventory_payload)))


async def api_add_in_view(request: Request):
    items = list(engine.stable)
    if not items:
        return JSONResponse({"added": [], "message": "Nothing is steadily in view yet."})

    def add():
        with engine.api_lock:
            engine.add_items(items, engine.api)
    await run_in_threadpool(add)
    msg = "Added " + ", ".join(f"{i['qty']} {plural(i['name'], i['qty'])}" if i["qty"] > 1 else i["name"].replace("_", " ")
                               for i in items)
    engine.say(msg); engine.emit("inventory")
    if engine.settings["auto_plan"]:
        engine.schedule_plan()
    return JSONResponse(jsonable({"added": items, "message": msg}))


async def api_plan(request: Request):
    if request.method == "POST":
        started = engine.start_plan()
        return JSONResponse({"started": started, "status": engine.plan_status()})
    return JSONResponse(jsonable({"status": engine.plan_status(), "result": engine.plan}))


async def api_read_recipes(request: Request):
    recipes = ((engine.plan or {}).get("plan") or {}).get("recipes", [])
    return JSONResponse({"texts": [recipe_text(r) for r in recipes] or ["There are no recipes yet."]})


async def api_report(request: Request):
    def rep():
        with engine.api_lock:
            month = engine.api.inv.waste_report(date.today().replace(day=1))
            total = engine.api.inv.waste_report(date(2000, 1, 1))
            rows = engine.api.inv.active(date.today())
        return {"month": month, "all": total, "active": len(rows),
                "use_today": sum(r["days_left"] <= config.URGENT_DAYS and eligible_food(r) for r in rows),
                "check_first": sum(not eligible_food(r) for r in rows),
                "by_freshness": {**{lab: sum(r["fresh_label"] == lab and config.freshness_applies(r["name"]) for r in rows)
                                    for lab in ("fresh", "aging", "spoiled")},
                                 "packaged": sum(not config.freshness_applies(r["name"]) for r in rows)}}
    return JSONResponse(jsonable(await run_in_threadpool(rep)))


async def api_chat(request: Request):
    body = await request.json()
    msg = str(body.get("message", "")).strip()
    if not msg:
        return JSONResponse({"error": "empty message"}, status_code=400)

    def answer():
        helper = SimpleNamespace(inv=Inventory(), llm=engine.agents.llm)    # own connection for the chat agent
        res = build_chat_agent(helper, engine.settings["profile"]).invoke({"messages": [("user", msg)]})
        return res["messages"][-1].content
    try:
        return JSONResponse({"answer": await run_in_threadpool(answer)})
    except Exception as e:
        return JSONResponse({"error": f"{type(e).__name__}: {e}. Is Ollama running?"}, status_code=503)


_vision = {}


async def api_photo(request: Request):
    form = await request.form()
    up = form.get("file")
    if up is None:
        return JSONResponse({"error": "no file"}, status_code=400)
    data = await up.read()
    use_vlm = str(form.get("use_vlm", "false")).lower() == "true"

    def run():
        from perception.vision import VisionPipeline
        vp = _vision.get("vp") or _vision.setdefault("vp", VisionPipeline(use_vlm_fallback=False))
        vp.use_vlm = use_vlm
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            f.write(data)
        dets = vp.detect(f.name)
        Path(f.name).unlink(missing_ok=True)
        with engine.api_lock:
            engine.add_items(dets, engine.api)
        return dets
    try:
        dets = await run_in_threadpool(run)
    except Exception as e:
        return JSONResponse({"error": f"{type(e).__name__}: {e}"}, status_code=500)
    names = [d["name"] for d in dets]
    engine.emit("inventory")
    engine.say(("Found " + ", ".join(names)) if names else "I could not find any food in that photo.")
    if engine.settings["auto_plan"] and names:
        engine.schedule_plan()
    return JSONResponse(jsonable({"detections": [{k: d.get(k) for k in ("name", "conf", "fresh_label", "source")} for d in dets]}))


async def api_system(request: Request):
    def info():
        out = {"model": config.LLM_MODEL, "ollama": None}
        try:
            import psutil, shutil
            vm = psutil.virtual_memory()
            out.update(app_gb=round(psutil.Process().memory_info().rss / 1e9, 2), mem_free_gb=round(vm.available / 1e9, 1),
                       mem_total_gb=round(vm.total / 1e9), disk_free_gb=round(shutil.disk_usage(config.ROOT).free / 1e9, 1))
        except Exception:
            pass
        if config.LLM_PROVIDER == "ollama":
            try:
                import ollama
                out["ollama"] = [{"model": m.model, "gb": round(m.size / 1e9, 1)} for m in ollama.ps().models]
            except Exception:
                out["ollama"] = "offline"
        return out
    return JSONResponse(jsonable(await run_in_threadpool(info)))


# ====================================================================== live WebSocket
async def ws_live(ws: WebSocket):
    await ws.accept()
    last_seq, last_ev = 0, engine.event_id
    last_status = 0.0
    try:
        while True:
            f = engine.frame
            if f is not None and f["seq"] != last_seq and engine.settings["camera_on"]:
                last_seq = f["seq"]
                # binary message: 4-byte header length, JSON header (boxes for this frame), JPEG
                await ws.send_bytes(struct.pack(">I", len(f["header"])) + f["header"] + f["jpeg"])
            evs = engine.events_after(last_ev)
            if evs:
                last_ev = evs[-1]["id"]
                await ws.send_text(json.dumps({"type": "events", "events": evs}))
            now = time.time()
            if now - last_status > 1.0:
                last_status = now
                await ws.send_text(json.dumps({"type": "status", "fps": round(engine.fps, 1), "device": engine.device,
                                               "camera_on": engine.settings["camera_on"], "camera_error": engine.camera_error,
                                               "plan": engine.plan_status(), "stable": jsonable(engine.stable)
                                               if not engine.settings["camera_on"] else None}))
            await asyncio.sleep(0.01)
    except (WebSocketDisconnect, RuntimeError):
        pass


# ====================================================================== app
async def index(request: Request):
    page = DIST / "index.html"
    if not page.exists():
        return JSONResponse({"error": "web/dist is missing: the React app has not been built"}, status_code=500)
    return FileResponse(page, headers={"Cache-Control": "no-cache"})


from contextlib import asynccontextmanager


@asynccontextmanager
async def lifespan(app):
    engine.thread.start()
    yield
    engine.stop.set()
    engine.thread.join(timeout=3)


routes = [
    Route("/api/state", api_state),
    Route("/api/settings", api_settings, methods=["POST"]),
    Route("/api/inventory", api_inventory, methods=["GET", "POST"]),
    Route("/api/inventory/{id:int}/{action}", api_item, methods=["POST"]),
    Route("/api/add-in-view", api_add_in_view, methods=["POST"]),
    Route("/api/plan", api_plan, methods=["GET", "POST"]),
    Route("/api/plan/read", api_read_recipes),
    Route("/api/report", api_report),
    Route("/api/chat", api_chat, methods=["POST"]),
    Route("/api/photo", api_photo, methods=["POST"]),
    Route("/api/system", api_system),
    WebSocketRoute("/ws", ws_live),
    Route("/", index),
]
if (DIST / "assets").exists():
    routes.append(Mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets"))
app = Starlette(routes=routes, lifespan=lifespan)


def main():
    ap = argparse.ArgumentParser(description="FoodVision web app")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    url = f"http://localhost:{a.port}"
    print(f"\n  FoodVision is starting at {url}   (stop with Ctrl + C)\n", flush=True)
    if not a.no_browser:
        threading.Timer(2.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
