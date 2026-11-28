import React, { useEffect, useRef, useState } from 'react'
import { Sparkles, Send, Volume2, Bell } from 'lucide-react'
import { Card, CardHeader, Stat, Empty, Spinner, Switch, Bar } from '../components/ui'
import { PlanStatus, PlanResult } from '../components/Plan'
import { api } from '../lib/api'
import { voice } from '../lib/voice'
import { FRESH } from '../lib/fresh'

// ---------------------------------------------------------------- Recipes
export function RecipesPage({ app }) {
  const { plan, settings, toast, readRecipes } = app
  const [busy, setBusy] = useState(false)
  const planNow = async () => {
    setBusy(true)
    try { const r = await api.planNow(); if (!r.started) toast('A plan is already cooking.', 'info') }
    catch (e) { toast(e.message, 'error') } finally { setBusy(false) }
  }
  return (
    <div className="mx-auto max-w-4xl space-y-6">
      <section className="card relative overflow-hidden p-7 !bg-gradient-to-br from-herb-500/[0.14] via-cream-50 to-butter-500/[0.08]">
        <div className="holo absolute -right-4 -top-4 select-none text-[120px] leading-none opacity-30">🍲</div>
        <div className="label !text-herb-500">// Tonight's menu</div>
        <h2 className="font-display mt-1 max-w-lg text-3xl font-semibold leading-tight text-cocoa-900">Recipes that rescue your most urgent food</h2>
        <p className="mt-2 max-w-lg text-sm text-oat-600">Checked against your allergies and what is actually in your kitchen.</p>
        <button onClick={planNow} disabled={busy} className="btn-primary mt-5">{busy ? <Spinner size={15} /> : <Sparkles size={15} />} Plan new recipes</button>
      </section>
      <PlanStatus autoPlan={settings.auto_plan} />
      {plan ? <PlanResult result={plan} onRead={readRecipes} /> :
        <Card><Empty emoji="👩‍🍳" title="No recipes yet">Show food to the camera, or press Plan new recipes. Planning takes 1–3 minutes on a MacBook Air.</Empty></Card>}
      {plan?.notifications?.filter((n) => !n.startsWith('Suggested')).map((n, i) => (
        <div key={i} className="flex items-center gap-2 rounded-2xl border border-carrot-500/25 bg-carrot-500/[0.06] px-4 py-3 text-sm text-cocoa-700"><Bell size={15} className="text-carrot-500" />{n}</div>
      ))}
    </div>
  )
}

// ---------------------------------------------------------------- Assistant
const SUGGEST = ['🍽️ What should I cook tonight?', '⏰ What is about to go off?', '🥛 Something quick without dairy', '🥚 What can I make with eggs?']

export function AssistantPage({ app }) {
  const [msgs, setMsgs] = useState([{ role: 'assistant', text: "Hi! I'm your kitchen helper. I know what's in your fridge — ask me what to cook, what to use first, or what's about to go off." }])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [speakAnswers, setSpeakAnswers] = useState(true)
  const end = useRef()
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [msgs, busy])   // braces: newer browsers return a Promise here

  const send = async (q) => {
    q = (q ?? text).replace(/^\p{Extended_Pictographic}️?\s*/u, '').trim()
    if (!q || busy) return
    setText(''); setMsgs((m) => [...m, { role: 'user', text: q }]); setBusy(true)
    try {
      const r = await api.chat(q)
      setMsgs((m) => [...m, { role: 'assistant', text: r.answer }])
      if (speakAnswers) voice.speak(r.answer)
    } catch (e) { setMsgs((m) => [...m, { role: 'assistant', text: e.message, error: true }]) }
    finally { setBusy(false) }
  }

  return (
    <div className="mx-auto flex h-[calc(100vh-9rem)] max-w-3xl flex-col">
      <Card className="flex min-h-0 flex-1 flex-col">
        <CardHeader emoji="🧑‍🍳" title="Kitchen helper" subtitle="Checks your inventory before it answers"
                    right={<Switch checked={speakAnswers} onChange={setSpeakAnswers} label="Read answers" />} />
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-5 py-2">
          {msgs.map((m, i) => (
            <div key={i} className={`flex gap-3 ${m.role === 'user' ? 'flex-row-reverse' : ''}`}>
              <div className={`grid h-9 w-9 shrink-0 place-items-center rounded-2xl text-lg ${m.role === 'user' ? 'bg-butter-500/15' : 'bg-herb-500/15'}`}>
                {m.role === 'user' ? '🙂' : '🧑‍🍳'}
              </div>
              <div className={`max-w-[80%] whitespace-pre-wrap rounded-3xl px-4 py-3 text-sm leading-relaxed ${m.role === 'user' ? 'rounded-tr-md bg-herb-500 text-herb-950 shadow-neon' : m.error ? 'rounded-tl-md bg-tomato-500/10 text-tomato-400' : 'rounded-tl-md border border-cream-300 bg-cream-200/60 text-cocoa-700'}`}>{m.text}</div>
            </div>
          ))}
          {busy && <div className="flex items-center gap-2 pl-12 text-sm text-oat-500"><Spinner size={14} /> Thinking… (Llama can take a minute)</div>}
          <div ref={end} />
        </div>
        <div className="border-t border-cream-300 p-4">
          <div className="mb-3 flex flex-wrap gap-1.5">
            {SUGGEST.map((s) => <button key={s} onClick={() => send(s)} disabled={busy} className="rounded-full border border-cream-300 bg-cream-200/60 px-3 py-1.5 text-xs font-semibold text-cocoa-500 hover:border-herb-500/40 hover:text-herb-500">{s}</button>)}
          </div>
          <form onSubmit={(e) => { e.preventDefault(); send() }} className="flex gap-2">
            <input className="input flex-1 !rounded-full" placeholder="Ask about your food…" value={text} onChange={(e) => setText(e.target.value)} />
            <button className="btn-primary !px-4" disabled={busy || !text.trim()}><Send size={15} /></button>
          </form>
        </div>
      </Card>
    </div>
  )
}

// ---------------------------------------------------------------- Insights
export function InsightsPage({ app }) {
  const [rep, setRep] = useState(null)
  useEffect(() => { api.report().then(setRep).catch(() => {}) }, [app.inventory])
  if (!rep) return <div className="grid place-items-center py-20"><Spinner size={22} className="text-herb-500" /></div>
  const m = rep.month, cooked = m.cooked?.count || 0, wasted = (m.expired?.count || 0) + (m.discarded?.count || 0)
  const rate = cooked + wasted ? wasted / (cooked + wasted) : 0
  const fr = rep.by_freshness, totalFr = Object.values(fr).reduce((a, b) => a + b, 0) || 1
  const all = rep.all
  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Stat label="In your kitchen" value={rep.active} sub="items tracked now" emoji="🧺" bg="bg-cream-50" />
        <Stat label="Use today" value={rep.use_today} sub="items at 1 day or less" emoji="⏰" tone={rep.use_today ? 'text-tomato-400' : 'text-cocoa-900'} bg={rep.use_today ? 'bg-tomato-50' : 'bg-cream-50'} />
        <Stat label="Eaten this month" value={cooked} sub="marked cooked" emoji="🍽️" tone="text-herb-500 neon-text" bg="bg-herb-50" />
        <Stat label="Waste rate" value={`${Math.round(rate * 100)}%`} sub={`${wasted} wasted of ${cooked + wasted} finished this month`} emoji="🗑️" tone={rate > 0.3 ? 'text-tomato-400' : 'text-cocoa-900'} bg="bg-butter-50" />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card>
          <CardHeader emoji="🌿" title="How fresh is your kitchen?" subtitle="Freshness is judged by the camera for fruit and vegetables" />
          <div className="space-y-4 px-5 pb-6">
            {[['fresh', 'Fresh'], ['aging', 'Aging'], ['spoiled', 'Spoiled'], ['packaged', 'Packaged (shelf life only)']].map(([k, l]) => {
              const f = FRESH[k] || FRESH.none
              return (
                <div key={k}>
                  <div className="mb-1.5 flex justify-between text-sm"><span className={`font-semibold ${f.text}`}>{f.emoji} {l}</span><span className="font-semibold tabular-nums text-cocoa-500">{fr[k] || 0}</span></div>
                  <Bar value={(fr[k] || 0) / totalFr} className={f.bar} />
                </div>
              )
            })}
          </div>
        </Card>
        <Card>
          <CardHeader emoji="📒" title="Kitchen diary" subtitle="Everything recorded so far" />
          <div className="grid grid-cols-2 gap-3 px-5 pb-6">
            {[['added', 'Added', '🛒', 'bg-butter-50'], ['cooked', 'Cooked', '🍳', 'bg-herb-50'], ['discarded', 'Binned', '🗑️', 'bg-carrot-50'], ['expired', 'Expired', '⌛', 'bg-tomato-50']].map(([k, l, e, bg]) => (
              <div key={k} className={`rounded-2xl p-4 ${bg}`}>
                <div className="label">{e} {l}</div>
                <div className="tabular-nums mt-1 text-3xl font-semibold text-cocoa-900">{all[k]?.count || 0}</div>
              </div>
            ))}
          </div>
        </Card>
      </div>
    </div>
  )
}

// ---------------------------------------------------------------- Settings
const DIETS = ['none', 'vegetarian', 'halal', 'vegan']
const ALLERGEN_EMOJI = { peanut: '🥜', tree_nut: '🌰', dairy: '🥛', egg: '🥚', gluten: '🌾', shellfish: '🦐', fish: '🐟', soy: '🫘' }

export function SettingsPage({ app }) {
  const { settings, setSetting, allergens, system, model } = app
  const p = settings.profile
  const [staples, setStaples] = useState(p.staples.join(', '))
  const [, force] = useState(0)
  useEffect(() => voice.subscribe(() => force((x) => x + 1)), [])
  const setProfile = (patch) => setSetting({ profile: { ...p, ...patch } })
  const toggleAllergen = (a) => setProfile({ allergies: p.allergies.includes(a) ? p.allergies.filter((x) => x !== a) : [...p.allergies, a] })

  return (
    <div className="grid gap-6 lg:grid-cols-2">
      <Card>
        <CardHeader emoji="🏡" title="Your household" subtitle="Used for recipe plans and allergy checks" />
        <div className="space-y-5 px-5 pb-6">
          <div className="grid grid-cols-2 gap-3">
            <div><div className="label mb-1.5">People</div>
              <input type="number" min={1} max={12} className="input" value={p.household_size} onChange={(e) => setProfile({ household_size: Number(e.target.value) })} /></div>
            <div><div className="label mb-1.5">Diet</div>
              <select className="input" value={p.diet} onChange={(e) => setProfile({ diet: e.target.value })}>{DIETS.map((d) => <option key={d}>{d}</option>)}</select></div>
          </div>
          <div>
            <div className="label mb-2">Allergies</div>
            <div className="flex flex-wrap gap-1.5">
              {allergens.map((a) => {
                const on = p.allergies.includes(a)
                return <button key={a} onClick={() => toggleAllergen(a)} className={`rounded-full px-3 py-1.5 text-xs font-semibold transition ${on ? 'bg-tomato-500/20 text-tomato-400 ring-1 ring-inset ring-tomato-500/50' : 'border border-cream-300 bg-cream-200/60 text-cocoa-500 hover:border-tomato-500/40'}`}>{ALLERGEN_EMOJI[a] || '⚠️'} {a.replace('_', ' ')}</button>
              })}
            </div>
          </div>
          <div>
            <div className="label mb-1.5">Usual staples (for the shopping list)</div>
            <input className="input" value={staples} onChange={(e) => setStaples(e.target.value)}
                   onBlur={() => setProfile({ staples: staples.split(',').map((s) => s.trim()).filter(Boolean) })} />
          </div>
        </div>
      </Card>

      <Card>
        <CardHeader emoji="🔔" title="Voice" subtitle="Spoken alerts, items added and recipes" />
        <div className="space-y-5 px-5 pb-6">
          <Switch checked={settings.voice} onChange={(v) => setSetting({ voice: v })} label="Speak alerts and recipes" />
          <div>
            <div className="label mb-1.5">Voice</div>
            <select className="input" value={voice.voiceName} onChange={(e) => voice.setVoice(e.target.value)}>
              <option value="">System default</option>
              {voice.voices().map((v) => <option key={v.name} value={v.name}>{v.name} ({v.lang})</option>)}
            </select>
          </div>
          <div>
            <div className="mb-1.5 flex justify-between"><span className="label">Speed</span><span className="text-xs font-semibold tabular-nums text-cocoa-500">{voice.rate.toFixed(1)}×</span></div>
            <input type="range" min={0.7} max={1.5} step={0.1} value={voice.rate} onChange={(e) => voice.setRate(Number(e.target.value))} className="w-full accent-herb-500" />
          </div>
          <div className="flex gap-2">
            <button className="btn-primary" onClick={() => { voice.unlock(); voice.speak('Hello. The FoodVision voice is working.', { force: true }) }}><Volume2 size={15} /> Test voice</button>
            <button className="btn-ghost" onClick={() => voice.stop()}>Stop speaking</button>
          </div>
        </div>
      </Card>

      <Card className="lg:col-span-2">
        <CardHeader emoji="⚙️" title="Kitchen computer" subtitle="What is using your Mac's memory and disk" />
        <div className="grid gap-3 px-5 pb-6 sm:grid-cols-2 lg:grid-cols-4">
          <SysTile em="📦" label="This app" value={system?.app_gb != null ? `${system.app_gb} GB` : '–'} />
          <SysTile em="🧠" label="Mac memory free" value={system?.mem_free_gb != null ? `${system.mem_free_gb} / ${system.mem_total_gb} GB` : '–'} warn={system?.mem_free_gb < 1.5} />
          <SysTile em="💾" label="Disk free" value={system?.disk_free_gb != null ? `${system.disk_free_gb} GB` : '–'} warn={system?.disk_free_gb < 3} />
          <SysTile em="🦙" label={`Ollama · ${model}`} value={system?.ollama === 'offline' ? 'Not running' : (system?.ollama?.length ? system.ollama.map((m) => `${m.gb} GB`).join(', ') : 'Idle')} warn={system?.ollama === 'offline'} />
        </div>
      </Card>
    </div>
  )
}

function SysTile({ em, label, value, warn }) {
  return (
    <div className={`rounded-2xl border p-4 ${warn ? 'border-tomato-500/30 bg-tomato-500/10' : 'border-cream-300 bg-cream-200/40'}`}>
      <div className="label">{em} {label}</div>
      <div className={`tabular-nums mt-1.5 text-lg font-semibold ${warn ? 'text-tomato-400' : 'text-cocoa-900'}`}>{value}</div>
    </div>
  )
}
