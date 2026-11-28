// Spoken feedback with the browser's own voice (works offline on a Mac).
const synth = typeof window !== 'undefined' ? window.speechSynthesis : null
let enabled = true
let unlocked = false
let rate = Number(localStorage.getItem('fv.rate') || 1.0)
let voiceName = localStorage.getItem('fv.voice') || ''
let pending = 0
let speaking = false
const listeners = new Set()

export const voice = {
  supported: !!synth,
  get enabled() { return enabled },
  get unlocked() { return unlocked },
  get rate() { return rate },
  get voiceName() { return voiceName },
  get speaking() { return speaking },
  setEnabled(v) { enabled = v; if (!v) synth?.cancel(); emit() },
  setRate(v) { rate = v; localStorage.setItem('fv.rate', v); emit() },
  setVoice(v) { voiceName = v; localStorage.setItem('fv.voice', v); emit() },
  voices() { return synth ? synth.getVoices().filter((v) => v.lang?.startsWith('en')) : [] },
  unlock() {                     // browsers only allow speech after the user has clicked once
    if (!synth || unlocked) return
    synth.speak(new SpeechSynthesisUtterance(''))
    unlocked = true; emit()
  },
  speak(text, { force = false } = {}) {
    if (!synth || (!enabled && !force) || !text) return
    if (pending > 3) { synth.cancel(); pending = 0 }        // stay current: drop a backlog
    const u = new SpeechSynthesisUtterance(text)
    u.rate = rate
    const v = synth.getVoices().find((x) => x.name === voiceName)
    if (v) u.voice = v
    pending++
    u.onstart = () => { speaking = true; emit() }
    u.onend = u.onerror = () => { pending = Math.max(0, pending - 1); speaking = pending > 0 && synth.speaking; emit() }
    synth.speak(u)
  },
  stop() { synth?.cancel(); pending = 0; speaking = false; emit() },
  subscribe(f) { listeners.add(f); return () => listeners.delete(f) },
}
function emit() { listeners.forEach((f) => f()) }
if (synth) synth.onvoiceschanged = emit
