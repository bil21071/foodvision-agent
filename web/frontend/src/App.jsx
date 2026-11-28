import React, { useCallback, useEffect, useRef, useState } from 'react'
import { Volume2, VolumeX, WifiOff, HardDrive, Camera } from 'lucide-react'
import { Toasts, Pill, Spinner } from './components/ui'
import LivePage from './pages/LivePage'
import InventoryPage from './pages/InventoryPage'
import { RecipesPage, AssistantPage, InsightsPage, SettingsPage } from './pages/OtherPages'
import { api } from './lib/api'
import { connectLive } from './lib/live'
import { voice } from './lib/voice'
import { emoji } from './lib/fresh'
import { useStore, statusStore } from './lib/store'
import Boot from './components/Boot'
import { Backdrop, Orb } from './components/Fx'

const NAV = [
  { id: 'live', label: 'Live camera', em: '📷', title: 'Live camera', sub: 'Hold your food up to the camera' },
  { id: 'inventory', label: 'My kitchen', em: '🧺', title: 'My kitchen', sub: 'Everything in your fridge and pantry' },
  { id: 'recipes', label: 'Recipes', em: '🍲', title: 'Recipes', sub: 'Cook what needs eating first' },
  { id: 'assistant', label: 'Kitchen helper', em: '🧑‍🍳', title: 'Kitchen helper', sub: 'Ask anything about your food' },
  { id: 'insights', label: 'Insights', em: '📊', title: 'Insights', sub: 'How much you rescue and waste' },
  { id: 'settings', label: 'Settings', em: '⚙️', title: 'Settings', sub: 'Household, voice and system' },
]

function Clock() {
  const [t, setT] = useState(() => new Date())
  useEffect(() => { const i = setInterval(() => setT(new Date()), 1000); return () => clearInterval(i) }, [])
  return <span className="tabular-nums">{t.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })}</span>
}

function greeting() {
  const h = new Date().getHours()
  return h < 12 ? 'Good morning' : h < 18 ? 'Good afternoon' : 'Good evening'
}

export default function App() {
  const [page, setPage] = useState(() => location.hash.slice(1) || 'live')
  const [settings, setSettings] = useState(null)
  const [meta, setMeta] = useState({ detectors: [], allergens: [], model: '' })
  const [inventory, setInventory] = useState([])
  const [plan, setPlan] = useState(null)
  const [system, setSystem] = useState(null)
  const [toasts, setToasts] = useState([])
  const [voiceOk, setVoiceOk] = useState(voice.unlocked)
  const [booted, setBooted] = useState(() => { try { return sessionStorage.getItem('fv.booted') === '1' } catch { return false } })
  const enterSystem = () => { try { sessionStorage.setItem('fv.booted', '1') } catch {} ; setVoiceOk(true); setBooted(true) }
  const reboot = () => { try { sessionStorage.removeItem('fv.booted') } catch {} ; setBooted(false) }

  const toast = useCallback((text, tone = 'info') => {
    const id = Math.random().toString(36).slice(2)
    setToasts((t) => [...t.slice(-3), { id, text, tone }])
    setTimeout(() => setToasts((t) => t.filter((x) => x.id !== id)), 4500)
  }, [])

  const refreshInventory = useCallback(() => api.inventory().then(setInventory).catch(() => {}), [])
  const refreshPlan = useCallback(() => api.plan().then((r) => setPlan(r.result)).catch(() => {}), [])

  useEffect(() => {
    api.state().then((s) => { setSettings(s.settings); setMeta(s); voice.setEnabled(s.settings.voice) })
    refreshInventory(); refreshPlan()
    const sys = () => api.system().then(setSystem).catch(() => {})
    sys(); const t = setInterval(sys, 10000)
    const unlock = () => { voice.unlock(); setVoiceOk(true) }
    window.addEventListener('pointerdown', unlock, { once: true })
    window.addEventListener('keydown', unlock, { once: true })
    const close = connectLive((events) => {
      for (const e of events) {
        if (e.type === 'say') voice.speak(e.text)
        else if (e.type === 'inventory') refreshInventory()
        else if (e.type === 'added') toast(`${emoji(e.name)} ${e.kind === 'more' ? 'Now' : e.kind === 'worse' ? 'Freshness changed:' : 'Added'} ${e.qty > 1 ? e.qty + ' × ' : ''}${e.name.replace(/_/g, ' ')}`, 'success')
        else if (e.type === 'plan_ready') { refreshPlan(); toast(e.ok ? '🍲 Your recipe plan is ready' : 'Recipe planning failed. Is Ollama running?', e.ok ? 'success' : 'error') }
        else if (e.type === 'plan_started') toast('👩‍🍳 Cooking up recipes in the background…', 'info')
        else if (e.type === 'error') toast(e.text, 'error')
      }
    })
    return () => { close(); clearInterval(t) }
  }, [])

  useEffect(() => { if (location.hash.slice(1) !== page) location.hash = page }, [page])
  useEffect(() => {
    const onHash = () => setPage(location.hash.slice(1) || 'live')
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const setSetting = useCallback(async (patch) => {
    setSettings((s) => ({ ...s, ...patch })); if ('voice' in patch) voice.setEnabled(patch.voice)
    try { const s = await api.settings(patch); setSettings(s) } catch (e) { toast(e.message, 'error') }
  }, [toast])

  const readRecipes = useCallback(async () => {
    voice.unlock()
    const r = await api.readRecipes(); r.texts.forEach((t) => voice.speak(t, { force: true }))
  }, [])

  if (!settings) return <div className="grid h-full place-items-center"><div className="flex flex-col items-center gap-3"><div className="holo animate-bob text-5xl">🥕</div><div className="font-mono text-xs uppercase tracking-[0.25em] text-butter-400">Booting FoodVision</div><Spinner size={18} className="text-herb-500" /></div></div>

  const app = { settings, setSetting, detectors: meta.detectors, allergens: meta.allergens, model: meta.model,
    inventory, setInventory, plan, system, toast, go: setPage, readRecipes }
  const current = NAV.find((n) => n.id === page) || NAV[0]
  const useToday = inventory.filter((r) => r.days_left <= 1).length

  return (
    <div className="relative flex h-full">
      <Backdrop />
      {!booted && <Boot onEnter={enterSystem} cameraOn={settings.camera_on} inventoryCount={inventory.length} />}
      <aside className="relative hidden w-[264px] shrink-0 flex-col overflow-hidden border-r border-cream-300/70 bg-black/40 px-4 py-6 backdrop-blur-xl md:flex">
        <div className="pointer-events-none absolute -bottom-24 -left-24 h-64 w-64 rounded-full bg-herb-500/10 blur-3xl" />
        <div className="pointer-events-none absolute -right-20 top-32 h-48 w-48 rounded-full bg-butter-500/10 blur-3xl" />
        <div className="relative flex items-center gap-3 px-2">
          <div className="holo grid h-11 w-11 place-items-center rounded-2xl border border-herb-500/40 bg-herb-500/10 text-2xl shadow-neon">🥕</div>
          <div>
            <div className="font-orbit text-[17px] font-black leading-none text-cocoa-900">FOOD<span className="text-herb-500 neon-text">VISION</span></div>
            <div className="mt-1.5 font-mono text-[9.5px] font-semibold uppercase tracking-[0.22em] text-butter-400">Neural kitchen OS</div>
          </div>
        </div>
        <nav className="relative mt-9 space-y-1">
          {NAV.map((n) => {
            const active = n.id === page
            const badge = n.id === 'inventory' ? (useToday || null) : null
            return (
              <button key={n.id} onClick={() => setPage(n.id)}
                      className={`flex w-full items-center gap-3 rounded-2xl px-3 py-2.5 text-[14px] font-semibold transition ${active ? 'bg-herb-500/10 text-herb-500 ring-1 ring-inset ring-herb-500/30 shadow-[0_0_24px_-8px_rgba(156,255,61,.6)]' : 'text-oat-600 hover:bg-cream-200/60 hover:text-cocoa-900'}`}>
                <span className={`grid h-8 w-8 place-items-center rounded-xl text-base holo ${active ? 'bg-herb-500/15' : 'bg-cream-200/70'}`}>{n.em}</span>
                {n.label}
                {badge && <span className="tabular-nums ml-auto rounded-full bg-tomato-500 px-2 py-0.5 text-[10px] font-bold text-white shadow-[0_0_12px_rgba(255,61,110,.7)]">{badge}</span>}
              </button>
            )
          })}
        </nav>
        <div className="relative mt-auto space-y-2 rounded-2xl border border-cream-300/70 bg-cream-200/40 p-4 font-mono text-[11px] text-oat-600"><div className="mb-1 text-[9.5px] font-bold uppercase tracking-[0.2em] text-butter-400">// System</div>
          <div className="flex items-center justify-between"><span>🧠 Memory free</span><span className="font-semibold tabular-nums text-cocoa-900">{system?.mem_free_gb ?? '–'} GB</span></div>
          <div className="flex items-center justify-between"><span>💾 Disk free</span>
            <span className={`font-semibold tabular-nums ${system?.disk_free_gb < 3 ? 'text-tomato-400' : 'text-cocoa-900'}`}>{system?.disk_free_gb ?? '–'} GB</span></div>
          <div className="flex items-center justify-between"><span>🦙 Planner</span><span className="truncate pl-2 font-semibold text-cocoa-900">{meta.model}</span></div>
          <button onClick={reboot} className="mt-2 w-full rounded-lg border border-butter-500/30 py-1.5 text-[10px] font-bold uppercase tracking-[0.2em] text-butter-400 hover:bg-butter-500/10">↻ Replay intro</button>
        </div>
      </aside>

      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 border-b border-cream-300/70 bg-black/30 backdrop-blur-xl">
          <div className="flex items-center gap-3 px-5 py-4 md:px-8">
            <div className="min-w-0">
              <div className="font-mono text-[10.5px] font-semibold uppercase tracking-[0.18em] text-butter-400"><Clock /> · {greeting()} · {current.sub}</div>
              <h1 className="font-orbit mt-1 truncate text-xl font-bold uppercase text-cocoa-900"><span className="holo">{current.em}</span> <span className="holo-text">{current.title}</span></h1>
            </div>
            <div className="ml-auto flex items-center gap-2">
              <LiveBadge cameraOn={settings.camera_on} />
              <Orb size={36} />
              {system?.disk_free_gb < 3 && <Pill tone="red" icon={HardDrive}>Disk almost full</Pill>}
              <button onClick={() => { voice.unlock(); setVoiceOk(true); setSetting({ voice: !settings.voice }) }}
                      title={settings.voice ? 'Voice on' : 'Voice off'}
                      className={`grid h-10 w-10 place-items-center rounded-full border transition ${settings.voice ? 'border-herb-500/40 bg-herb-500/10 text-herb-500 shadow-neon' : 'border-cream-300 bg-cream-200/60 text-oat-400'}`}>
                {settings.voice ? <Volume2 size={17} /> : <VolumeX size={17} />}
              </button>
            </div>
          </div>
          <div className="flex gap-1 overflow-x-auto px-4 pb-2 md:hidden">
            {NAV.map((n) => (
              <button key={n.id} onClick={() => setPage(n.id)} className={`flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold ${n.id === page ? 'bg-herb-500 text-herb-950' : 'bg-cream-200/80 text-cocoa-500'}`}>
                {n.em} {n.label}
              </button>
            ))}
          </div>
          {settings.voice && !voiceOk && voice.supported && (
            <button onClick={() => { voice.unlock(); setVoiceOk(true) }} className="w-full border-t border-butter-500/20 bg-butter-500/10 py-2 text-center font-mono text-[11px] font-semibold uppercase tracking-wider text-butter-400 hover:bg-butter-500/15">
              🔔 Click anywhere to turn on spoken alerts (browsers need one click before they may speak)
            </button>
          )}
        </header>

        <main className="relative flex-1 overflow-y-auto px-5 py-6 md:px-8">
          {page === 'live' && <LivePage app={app} />}
          {page === 'inventory' && <InventoryPage app={app} />}
          {page === 'recipes' && <RecipesPage app={app} />}
          {page === 'assistant' && <AssistantPage app={app} />}
          {page === 'insights' && <InsightsPage app={app} />}
          {page === 'settings' && <SettingsPage app={app} />}
        </main>
      </div>
      <Toasts items={toasts} onClose={(id) => setToasts((t) => t.filter((x) => x.id !== id))} />
    </div>
  )
}

function LiveBadge({ cameraOn }) {
  const st = useStore(statusStore)
  if (!st.connected) return <Pill tone="red" icon={WifiOff}>Server offline</Pill>
  if (!cameraOn) return <Pill icon={Camera}>Camera off</Pill>
  if (st.camera_error) return <Pill tone="red" icon={Camera}>Camera problem</Pill>
  return <Pill tone="green" pulse>Live · <span className="tabular-nums">{st.fps.toFixed(1)}</span> FPS</Pill>
}
