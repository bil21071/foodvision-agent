"""Interface layer: Streamlit app.   Run:  streamlit run app.py"""
import json, os, tempfile, time
from datetime import date

import pandas as pd
import streamlit as st

import config
from memory.inventory import Inventory
from agents.graph import FoodVisionAgents, build_chat_agent
from utils.voice import Speaker, plan_summary, recipe_text

st.set_page_config(page_title="FoodVision-Agent", page_icon="🥬", layout="wide")


@st.cache_resource
def get_agents():
    return FoodVisionAgents(Inventory())


@st.cache_resource(max_entries=1)          # only one detector in memory: switching frees the other
def get_live(weights: str):
    from perception.live import LiveDetector
    return LiveDetector(weights=weights)


@st.cache_resource
def get_speaker():
    return Speaker()


@st.cache_resource
def get_planner(_llm):
    from agents.background import BackgroundPlanner
    return BackgroundPlanner(_llm)


agents, speaker = get_agents(), get_speaker()
planner = get_planner(agents.llm)
ss = st.session_state

with st.sidebar:
    st.header("Household profile")
    user = {"household_size": st.number_input("People", 1, 10, 2),
            "diet": st.selectbox("Diet", ["none", "vegetarian", "halal", "vegan"]),
            "allergies": st.multiselect("Allergies", ["peanut", "tree_nut", "dairy", "egg", "gluten", "shellfish", "fish", "soy"]),
            "staples": [s.strip() for s in st.text_input("Usual staples", "milk, eggs, bread, rice, tomato").split(",")]}
    today = st.date_input("Today", date.today())
    st.header("Voice")
    speaker.enabled = st.toggle("🔊 Speak alerts and recipes", value=True,
                                help="Uses the computer's built-in voice (macOS: say); works offline")
    if not speaker.available:
        st.caption("No system voice found: spoken text is printed in the terminal instead.")
    v1, v2 = st.columns(2)
    if v1.button("🔈 Test voice"):
        speaker.say("Hello. The FoodVision voice is working.", dedupe_s=0)
    if v2.button("🔇 Stop speaking"):
        speaker.stop()
    st.caption(f"Voice: {speaker.backend or 'none'}" + (f" · last error: {speaker.error}" if speaker.error else "")
               + (f" · last said: “{speaker.last[:60]}”" if speaker.last else ""))


with st.sidebar:
    st.header("System")
    try:
        import psutil, shutil
        vm, rss = psutil.virtual_memory(), psutil.Process().memory_info().rss
        disk = shutil.disk_usage(config.ROOT)
        st.caption(f"This app: {rss / 1e9:.1f} GB · Mac memory free: {vm.available / 1e9:.1f} of "
                   f"{vm.total / 1e9:.0f} GB · disk free: {disk.free / 1e9:.1f} GB")
        if disk.free < 3e9:
            st.warning("Less than 3 GB of disk free: macOS cannot swap, so everything slows down.")
    except Exception:
        pass
    if config.LLM_PROVIDER == "ollama":
        try:
            import ollama
            loaded = ollama.ps().models
            st.caption("Ollama in memory: " + (", ".join(f"{m.model} ({m.size / 1e9:.1f} GB)" for m in loaded)
                                               or "nothing (loads when planning)"))
        except Exception:
            st.caption("Ollama is not running: open the Ollama app before planning recipes.")
    st.caption(f"Planner model: {config.LLM_MODEL}")


# ------------------------------------------------------------------ shared views
def urgent_names(day):
    return [r["name"] for r in agents.inv.active(day) if r["days_left"] <= config.URGENT_DAYS]


def announce_urgent(day):
    """Say 'Use today: ...' when the set of items to use today changes."""
    names = urgent_names(day)
    if names and set(names) != set(ss.get("spoken_urgent", [])):
        speaker.say("Use today: " + " and ".join(n.replace("_", " ") for n in names), dedupe_s=30)
    ss.spoken_urgent = names


def render_inventory(ph, day):
    rows = agents.inv.active(day)
    if not rows:
        ph.write("Inventory is empty. Show items to the camera on the Live tab, upload a photo or add one by hand.")
        return
    df = pd.DataFrame(rows)[["id", "name", "qty", "fresh_label", "days_left", "priority", "est_expiry", "source"]]
    df["qty"] = df["qty"].map(lambda q: int(q) if float(q).is_integer() else q)
    colour = lambda d: "background-color:#f8d7da" if d <= 1 else ("background-color:#fff3cd" if d <= 3 else "")
    ph.dataframe(df.style.map(colour, subset=["days_left"]), width="stretch", hide_index=True)


def render_alerts(ph, day):
    names = urgent_names(day)
    if names:
        ph.error("⏰ Use today: " + ", ".join(names))
    else:
        ph.empty()


def render_report(ph, day):
    rep = agents.inv.waste_report(day.replace(day=1))
    with ph.container():
        st.write("This month:", rep)
        exp, used = rep.get("expired", {}).get("count", 0), rep.get("cooked", {}).get("count", 0)
        if exp + used:
            st.metric("Share of finished items that were wasted", f"{100 * exp / (exp + used):.1f}%")


def render_plan(ph, out):
    with ph.container():
        if not out:
            return
        if out.get("error"):
            st.error("Recipe planning failed: " + out["error"] + "  (Is Ollama running?)")
            return
        st.success(f"Recipe plan ({out['latency_s']} s)")
        for n in out.get("notifications", []):
            st.info(n)
        if out.get("shopping_list"):
            st.write("**Shopping list:** " + ", ".join(out["shopping_list"]))
        for r in out.get("plan", {}).get("recipes", []):
            with st.expander(r.get("title", "Recipe")):
                st.write("**Ingredients:** " + ", ".join(r.get("ingredients", [])))
                for i, step in enumerate(r.get("steps", []), 1):
                    st.write(f"{i}. {step}")
        with st.expander("Agent trace"):
            st.code("\n".join(out.get("trace", [])))


def new_plan(out, day):
    """A plan arrived (button, photo or background): keep it, speak it."""
    ss.plan_result = out
    speaker.say("Recipe planning failed." if out.get("error") else plan_summary(out), dedupe_s=5)
    if not out.get("error"):
        announce_urgent(day)


res = planner.poll()                           # a background plan may have finished since the last run
if res:
    new_plan(res, today)

tab_live, tab_scan, tab_inv, tab_plan, tab_chat, tab_rep = st.tabs(
    ["🎥 Live", "📷 Photo", "🧊 Inventory", "🍳 Plan", "💬 Chat", "📊 Report"])

with tab_live:
    if not config.DETECTOR_WEIGHTS.exists():
        st.warning(f"The detector weights ({config.DETECTOR_WEIGHTS.name}) are missing, so live detection is off.")
    c1, c2, c3, c4 = st.columns([1, 1, 1, 1])
    live_on = c1.toggle("Camera on", key="live_on", value=config.DETECTOR_WEIGHTS.exists(),
                        disabled=not config.DETECTOR_WEIGHTS.exists())   # starts on by itself
    auto_add = c2.toggle("Auto-add items", value=True,
                         help=f"Items that stay in view for {config.AUTO_ADD_SECONDS:g} s go into the inventory by themselves")
    auto_plan = c3.toggle("Auto-plan recipes", value=True,
                          help=f"Plans recipes in the background {config.AUTO_PLAN_DELAY} s after new items arrive")
    cam = c4.number_input("Camera", 0, 5, 0, help="0 = built-in camera; 1 or 2 = iPhone (Continuity Camera) or USB camera")
    avail = {k: v for k, v in config.LIVE_DETECTORS.items() if v.exists()} or {"default": config.DETECTOR_WEIGHTS}
    live_weights = avail[st.radio("Live detector", list(avail), horizontal=True,
                                  help="Fast uses less memory and gives more FPS; accurate finds a few more items")]
    use_vlm = st.checkbox("Ask LLaVA about unsure items when adding by hand (slow)", value=False,
                          help=f"For items with confidence below {config.CONF_THRESHOLD}; several seconds per item")
    b1, b2, b3 = st.columns(3)
    add_live = b1.button("➕ Add items in view now", disabled=not live_on)
    plan_now = b2.button("🍳 Plan recipes now")
    read_out = b3.button("🔊 Read the recipes aloud")
    frame_ph, status_ph, alerts_ph = st.empty(), st.empty(), st.empty()
    plan_ph = st.empty()

    if add_live:
        live = get_live(str(live_weights))
        items = live.stable_items()
        if not items:
            st.warning("Nothing is steadily in view yet. Hold the items in front of the camera for a second.")
        else:
            if use_vlm:
                with st.spinner("Asking LLaVA about unsure items…"):
                    items = live.finalize(items, True)
            agents.run_event("live", user=user, detections=items, today=today)
            msg = "Added " + ", ".join(f"{i['name']} ×{i['qty']}" for i in items)
            st.toast(msg, icon="✅"); speaker.say(msg.replace("×", "times"), dedupe_s=5)
            announce_urgent(today)
            if auto_plan:
                ss.plan_due = max(time.time() + config.AUTO_PLAN_DELAY, ss.get("last_plan_t", 0) + config.AUTO_PLAN_MIN_GAP)
    if plan_now:
        ss.last_plan_t = time.time()
        if planner.submit(user, today):
            st.toast("Planning recipes in the background…", icon="🍳")
        ss.plan_due = None
    if read_out:
        recipes = ((ss.get("plan_result") or {}).get("plan") or {}).get("recipes", [])
        if not recipes:
            speaker.say("There are no recipes yet.", dedupe_s=0)
        for r in recipes:
            speaker.say(recipe_text(r), dedupe_s=0)
    render_alerts(alerts_ph, today)
    if planner.busy():
        plan_ph.info("🍳 Planning recipes in the background… the camera keeps running.")
    else:
        render_plan(plan_ph, ss.get("plan_result"))

with tab_scan:
    st.caption("One photo at a time, with LLaVA for unsure items and Llama for the plan, so it takes a while. "
               "For real-time detection use the 🎥 Live tab.")
    use_cam = st.checkbox("Use the browser camera", value=False)   # off: keeps the camera free for the Live tab
    img = (st.camera_input("Take a fridge photo") if use_cam else None) or \
        st.file_uploader("Upload a fridge photo", type=["jpg", "jpeg", "png"])
    if img and st.button("Analyse photo", type="primary", disabled=not config.DETECTOR_WEIGHTS.exists()):
        with tempfile.NamedTemporaryFile(suffix=".jpg", delete=False) as f:
            f.write(img.getvalue())
        with st.spinner("Detecting items and planning…"):
            out = agents.run_event("photo", user=user, image=f.name, today=today)
        new_plan(out, today)
        render_plan(st.empty(), out)

with tab_inv:
    inv_ph = st.empty()
    render_inventory(inv_ph, today)
    rows = agents.inv.active(today)
    c1, c2, c3, c4 = st.columns([3, 1, 1, 1])
    item = c1.selectbox("Item", rows, format_func=lambda r: f"{r['id']} · {r['name']}",
                        placeholder="No items yet", help="The table above updates live; press Refresh to update this list")
    if c2.button("Mark cooked", disabled=item is None):
        agents.run_event("feedback", user=user, feedback={"item_id": item["id"], "event": "cooked"}, today=today); st.rerun()
    if c3.button("Mark discarded", disabled=item is None):
        agents.run_event("feedback", user=user, feedback={"item_id": item["id"], "event": "discarded"}, today=today); st.rerun()
    if c4.button("🔄 Refresh"):
        st.rerun()
    with st.form("add"):
        n = st.text_input("Add item manually"); q = st.number_input("Qty", 1, 50, 1)
        if st.form_submit_button("Add") and n:
            agents.inv.upsert({"name": n, "qty": q, "source": "manual"}, today); st.rerun()

with tab_plan:
    if st.button("Run daily check", type="primary"):
        with st.spinner("Planning…"):
            new_plan(agents.run_event("tick", user=user, today=today), today)
    plan_tab_ph = st.empty()
    render_plan(plan_tab_ph, ss.get("plan_result"))

with tab_chat:
    if "chat" not in ss:
        ss.chat = []
    for role, msg in ss.chat:
        st.chat_message(role).write(msg)
    if q := st.chat_input("e.g. What can I cook tonight without dairy?"):
        ss.chat.append(("user", q)); st.chat_message("user").write(q)
        res = build_chat_agent(agents, user).invoke({"messages": [("user", q)]})
        ans = res["messages"][-1].content
        ss.chat.append(("assistant", ans)); st.chat_message("assistant").write(ans)

with tab_rep:
    rep_ph = st.empty()
    render_report(rep_ph, today)


CHIP = {"fresh": "#2e9e3e", "aging": "#e8890c", "spoiled": "#d93636"}


def plan_status(auto_plan):
    """Tell the user what the recipe planner is doing, so a 1-3 minute plan does not look broken."""
    if planner.busy():
        return f"🍳 planning recipes… {planner.elapsed()} s (Llama usually needs 1–3 minutes on this Mac)"
    due = ss.get("plan_due")
    if auto_plan and due:
        left = max(0, int(due - time.time()))
        return f"🍳 next recipe plan in {left // 60}:{left % 60:02d}"
    if auto_plan:
        return "🍳 auto-plan waits for new items in view"
    return ""


def detected_chips(items, fps, device, planning):
    from perception.live import days_text
    head = (f"<div style='margin:6px 0;color:#888'>{fps:.1f} FPS on {device}"
            + (f" · <b style='color:#e8890c'>{planning}</b>" if planning else "") + "</div>")
    if not items:
        return head + "<div style='color:#888'>Nothing steadily in view yet: hold an item in front of the camera.</div>"
    chips = "".join(
        f"<span style='display:inline-block;margin:4px 6px 4px 0;padding:8px 14px;border-radius:18px;"
        f"background:{CHIP.get(i.get('fresh_label'), '#777')};color:white;font-size:1.05rem;font-weight:600'>"
        f"{i['name'].replace('_', ' ')} ×{i['qty']} · {i.get('fresh_label', 'shelf life')} · "
        f"{days_text(i.get('days_left_est', 0), i.get('fresh_label'))}</span>" for i in items)
    return head + chips


def show_frame(ph, bgr):
    """Send one video frame as an inline JPEG. st.image would store every frame on the server until the
    page's run ends, and the live loop never ends, so memory grew by ~1 MB per frame (GBs in minutes)."""
    import base64, cv2
    ok, buf = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 80])
    if ok:
        ph.markdown(f"<img src='data:image/jpeg;base64,{base64.b64encode(buf).decode()}' "
                    "style='width:100%;border-radius:8px'>", unsafe_allow_html=True)


def refresh_views():
    render_inventory(inv_ph, today); render_alerts(alerts_ph, today); render_report(rep_ph, today)


# ---- Camera off: still pick up a background plan when it finishes.
if not live_on and planner.busy():
    @st.fragment(run_every=2)
    def wait_for_plan():
        if not planner.busy():
            st.rerun()
    wait_for_plan()

# ---- Live video loop. It runs last, after every tab is drawn, and stops by itself when the page reruns
# (any click), so the camera is released and opened again on the next run. While it runs it also keeps
# the inventory, alerts, report and plan up to date and starts background planning.
if live_on:
    import cv2
    from perception.live import AutoAdder, open_camera
    status_ph.info("Loading the detector… (the first time takes a few seconds)")
    live = get_live(str(live_weights))
    source = os.getenv("FV_CAMERA", str(cam))        # FV_CAMERA=clip.mp4 replays a video file instead
    status_ph.info(f"Opening camera {source}…")
    cap = open_camera(source)
    auto = ss.setdefault("auto_adder", AutoAdder())
    if cap is None:
        status_ph.error(f"Camera {source} could not be opened. On a Mac, allow camera access for the app you "
                        "started Streamlit from (Terminal / VS Code): System Settings > Privacy & Security > Camera, "
                        "then restart it.")
    else:
        live.reset()
        fails = 0
        try:
            while True:
                ok, frame = cap.read()
                if not ok:
                    if not str(source).isdigit():         # video file: loop it
                        cap.set(cv2.CAP_PROP_POS_FRAMES, 0); continue
                    fails += 1                            # camera: retry, then reopen it, before giving up
                    if fails in (20, 60):
                        status_ph.info("The camera paused; reconnecting…")
                        cap.release(); time.sleep(0.5)
                        cap = open_camera(source) or cap
                    if fails > 100:
                        status_ph.error("The camera stopped sending frames. Another program is probably using it: an "
                                        "older copy of this app (stopped with Ctrl + Z instead of Ctrl + C), FaceTime, "
                                        "Zoom or Photo Booth. Close it, then switch Camera on off and on again.")
                        break
                    time.sleep(0.03); continue
                fails = 0
                busy = planner.busy()
                live.imgsz = config.LIVE_IMGSZ_BUSY if busy else config.LIVE_IMGSZ
                out, _ = live.process(frame)
                if out.shape[1] > config.LIVE_DISPLAY_WIDTH:
                    w = config.LIVE_DISPLAY_WIDTH
                    out = cv2.resize(out, (w, round(out.shape[0] * w / out.shape[1])), interpolation=cv2.INTER_AREA)
                show_frame(frame_ph, out)
                if now_clean := (time.time() - ss.get("clean_t", 0) > 10):  # free anything else left over
                    ss.clean_t = time.time()
                    from streamlit.runtime import get_instance
                    get_instance().media_file_mgr.remove_orphaned_files()
                    live.free_gpu_cache()
                items, now = live.stable_items(), time.time()
                if now - ss.get("chips_t", 0) > 0.5:          # coloured list of what is in view, twice a second
                    ss.chips_t = now
                    status_ph.markdown(detected_chips(items, live.fps, live.device, plan_status(auto_plan)),
                                       unsafe_allow_html=True)

                if auto_add:
                    changes = auto.step(items, now)
                    if changes:
                        try:
                            agents.run_event("live", user=user, detections=[c["item"] for c in changes], today=today)
                        except Exception as e:                # e.g. disk full: keep the video running
                            alerts_ph.warning(f"Could not save to the inventory ({type(e).__name__}: {e}). "
                                              "Is the disk full? Free some space; the camera keeps running.")
                            auto.added.clear(); continue
                        for c in changes:
                            speaker.say(c["say"], dedupe_s=10)
                        refresh_views(); announce_urgent(today)
                        if auto_plan and any(c["kind"] != "more" for c in changes) and not ss.get("plan_due"):
                            # new or worse items: plan after a short pause, at most once per AUTO_PLAN_MIN_GAP
                            ss.plan_due = max(now + config.AUTO_PLAN_DELAY,
                                              ss.get("last_plan_t", 0) + config.AUTO_PLAN_MIN_GAP)
                due = ss.get("plan_due")
                if auto_plan and due and now >= due and planner.submit(user, today):
                    ss.plan_due, ss.last_plan_t = None, now
                    speaker.say("Planning recipes.", dedupe_s=60)
                    plan_ph.info("🍳 Planning recipes in the background (usually 1–3 minutes on this Mac)… "
                                 "the camera keeps running. The plan appears here and is read out when it is ready.")
                res = planner.poll()
                if res:
                    new_plan(res, today)
                    render_plan(plan_ph, res); render_plan(plan_tab_ph, res); refresh_views()
        finally:
            cap.release()
