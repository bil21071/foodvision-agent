"""Spoken feedback with the computer's built-in voice: no downloads, works offline.

macOS: `say`.  Windows: System.Speech through PowerShell.  Linux: espeak / spd-say if installed.
Speech runs on a background thread, one sentence after another, so the live video never waits for it.
The same sentence is not repeated within `dedupe_s` seconds, and a backlog is dropped so the voice
stays in step with what the camera sees.
"""
import os, platform, queue, shutil, subprocess, threading, time

import config


class Speaker:
    def __init__(self, voice: str | None = config.VOICE_NAME, rate: int = config.VOICE_RATE):
        self.enabled, self.voice, self.rate = True, voice, rate
        self.q: queue.Queue = queue.Queue()
        self.recent: dict[str, float] = {}
        self.proc, self.last, self.error = None, None, None
        self.backend = self._find_backend()
        threading.Thread(target=self._run, daemon=True).start()

    @staticmethod
    def _find_backend():
        if shutil.which("say"):
            return "say"
        if platform.system() == "Windows" and shutil.which("powershell"):
            return "powershell"
        for b in ("espeak", "spd-say"):
            if shutil.which(b):
                return b
        return None

    @property
    def available(self) -> bool:
        return self.backend is not None

    def say(self, text: str, dedupe_s: float = 60):
        text = " ".join((text or "").split())
        if not self.enabled or not text:
            return
        now = time.time()
        if now - self.recent.get(text, -1e9) < dedupe_s:
            return
        self.recent[text] = now
        while self.q.qsize() >= 3:                     # stay current: drop the oldest waiting sentence
            try:
                self.q.get_nowait()
            except queue.Empty:
                break
        self.q.put(text)

    def stop(self):
        """Stop talking now and forget what was waiting."""
        while not self.q.empty():
            try:
                self.q.get_nowait()
            except queue.Empty:
                break
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()

    def _cmd(self, text):
        if self.backend == "say":
            return ["say"] + (["-v", self.voice] if self.voice else []) + ["-r", str(self.rate), text], None
        if self.backend == "powershell":
            ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  "$s.Speak($env:FV_SAY)")
            return ["powershell", "-NoProfile", "-Command", ps], {**os.environ, "FV_SAY": text}
        if self.backend == "espeak":
            return ["espeak", "-s", str(self.rate), text], None
        return ["spd-say", "-w", text], None

    def _run(self):
        while True:
            text = self.q.get()
            if not self.enabled:
                continue
            print(f"🔊 {text}", flush=True)              # also shown in the terminal, so you can see it work
            self.last = text
            if self.backend is None:
                self.error = "no system voice found"
                continue
            try:
                cmd, env = self._cmd(text)
                self.proc = subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
                _, err = self.proc.communicate()
                if self.proc.returncode not in (0, -15):  # -15: stopped with "Stop speaking"
                    self.error = f"{self.backend} exited with {self.proc.returncode}: {err.decode(errors='ignore').strip()[:200]}"
                    print(f"🔊 voice error: {self.error}", flush=True)
                else:
                    self.error = None
            except Exception as e:                       # never let the voice thread die
                self.error = f"{type(e).__name__}: {e}"
                print(f"🔊 voice error: {self.error}", flush=True)


def plural(name: str, n: int) -> str:
    """'banana', 2 -> 'bananas'; 'tomato', 3 -> 'tomatoes'; 'berry', 2 -> 'berries'."""
    name = name.replace("_", " ")
    if n == 1 or name.endswith("s"):
        return name
    if name.endswith(("ch", "sh", "x", "o")):
        return name + "es"
    if name.endswith("y") and name[-2:-1] not in "aeiou":
        return name[:-1] + "ies"
    return name + "s"


def plan_summary(out: dict) -> str:
    recipes = (out.get("plan") or {}).get("recipes", [])
    if not recipes:
        chk = out.get("plan_check") or {}
        if chk.get("no_eligible"):
            return "No recipe yet. There is nothing eligible to cook with."
        if (out.get("plan") or {}).get("rejected"):
            return "No recipe recommended. The plan did not pass the inventory and allergen checks."
        return "I could not make a recipe plan this time."
    parts = [f"{['One', 'Two', 'Three', 'Four'][i] if i < 4 else i + 1}: {r.get('title', 'a recipe')}"
             + (f", using {', '.join(r.get('uses_urgent', []))}" if r.get("uses_urgent") else "")
             for i, r in enumerate(recipes)]
    text = "Recipe ideas are ready. " + ". ".join(parts) + "."
    if not (out.get("plan_check") or {}).get("ok", True):
        text += " Please check the ingredients before cooking."
    return text


def recipe_text(r: dict) -> str:
    steps = " ".join(f"Step {i}: {s}." for i, s in enumerate(r.get("steps", []), 1))
    return f"{r.get('title', 'Recipe')}. You need: {', '.join(r.get('ingredients', []))}. {steps}"
