import React, { useState } from 'react'
import { Clock, ShieldCheck, ShieldAlert, ChevronDown, Volume2, Wand2 } from 'lucide-react'
import { useStore, statusStore } from '../lib/store'
import { Spinner, Pill } from './ui'
import { pretty, emoji } from '../lib/fresh'

export function PlanStatus({ autoPlan }) {
  const st = useStore(statusStore)
  const p = st.plan || { state: 'idle' }
  if (p.state === 'planning') {
    const pct = Math.min(0.95, p.elapsed / 150)
    return (
      <div className="rounded-2xl border border-butter-500/25 bg-butter-500/[0.06] p-4">
        <div className="flex items-center gap-2 text-sm font-semibold text-cocoa-700">
          <span className="animate-bob text-lg">👩‍🍳</span> Cooking up recipes… <span className="tabular-nums text-oat-500">{p.elapsed}s</span>
        </div>
        <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-cream-300/60">
          <div className="h-full rounded-full bg-gradient-to-r from-carrot-400 via-butter-400 to-herb-400 transition-all duration-1000" style={{ width: `${pct * 100}%` }} />
        </div>
        <p className="mt-2 text-xs text-oat-500">Llama is planning around your most urgent items. The camera keeps running.</p>
      </div>
    )
  }
  if (p.state === 'scheduled') {
    const m = Math.floor(p.in / 60), s = String(p.in % 60).padStart(2, '0')
    return <Pill icon={Clock} tone="blue">Next automatic plan in {m}:{s}</Pill>
  }
  return <Pill icon={Wand2}>{autoPlan ? 'Auto-plan waits for new items' : 'Auto-plan is off'}</Pill>
}

export function RecipeCard({ r, index, defaultOpen = false }) {
  const [open, setOpen] = useState(defaultOpen)
  const main = r.uses_urgent?.[0] || r.ingredients?.[0] || ''
  return (
    <div className="overflow-hidden rounded-2xl border border-cream-300 bg-cream-200/40">
      <div className="h-[2px] bg-gradient-to-r from-herb-500 via-butter-500 to-tomato-500" />
      <button onClick={() => setOpen(!open)} className="flex w-full items-center gap-3 px-4 py-3.5 text-left hover:bg-cream-200/60">
        <div className="holo grid h-11 w-11 shrink-0 place-items-center rounded-2xl border border-cream-300 bg-cream-100 text-2xl">{emoji(main)}</div>
        <div className="min-w-0 flex-1">
          <div className="font-mono text-[10.5px] font-semibold uppercase tracking-[0.16em] text-butter-400">Recipe 0{index + 1}</div>
          <div className="font-display truncate text-[16px] font-semibold text-cocoa-900">{r.title}</div>
          {r.uses_urgent?.length > 0 && (
            <div className="mt-1 flex flex-wrap gap-1">
              {r.uses_urgent.map((u) => <span key={u} className="rounded-full bg-tomato-500/10 px-2 py-0.5 text-[10.5px] font-semibold text-tomato-400 ring-1 ring-inset ring-tomato-500/25">{emoji(u)} uses {pretty(u)}</span>)}
            </div>
          )}
        </div>
        <ChevronDown size={18} className={`shrink-0 text-oat-400 transition ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="recipe-card grid gap-5 border-t border-cream-300 px-5 py-4 md:grid-cols-5">
          <div className="md:col-span-2">
            <div className="label mb-2">You need</div>
            <ul className="space-y-1.5">
              {(r.ingredients || []).map((x, i) => (
                <li key={i} className="flex items-start gap-2 text-sm text-cocoa-700">
                  <span className="mt-[3px] grid h-4 w-4 shrink-0 place-items-center rounded border border-herb-500/60 text-[9px] text-herb-500">✓</span>{x}
                </li>
              ))}
            </ul>
          </div>
          <div className="md:col-span-3">
            <div className="label mb-2">Method</div>
            <ol className="space-y-2">
              {(r.steps || []).map((x, i) => (
                <li key={i} className="flex gap-3 text-sm text-cocoa-700">
                  <span className="tabular-nums grid h-6 w-6 shrink-0 place-items-center rounded-full border border-herb-500/50 bg-herb-500/10 text-[11px] font-semibold text-herb-500 shadow-neon">{i + 1}</span>{x}
                </li>
              ))}
            </ol>
          </div>
        </div>
      )}
    </div>
  )
}

export function PlanResult({ result, compact = false, onRead }) {
  if (!result) return null
  if (result.error) {
    return <div className="rounded-2xl border border-tomato-500/30 bg-tomato-500/10 p-4 text-sm text-tomato-400">Recipe planning failed: {result.error}. Is the Ollama app open?</div>
  }
  const recipes = result.plan?.recipes || []
  const ok = result.plan_check?.ok
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        {ok ? <Pill icon={ShieldCheck} tone="green">Safe for your allergies and in stock</Pill>
            : <Pill icon={ShieldAlert} tone="amber">Check ingredients before cooking</Pill>}
        <Pill icon={Clock}>{Math.round(result.latency_s)}s · {result.attempts || 1} attempt{(result.attempts || 1) > 1 ? 's' : ''}</Pill>
        {onRead && <button onClick={onRead} className="btn-ghost !px-3 !py-1 text-xs"><Volume2 size={13} /> Read aloud</button>}
      </div>
      {recipes.length === 0 && <div className="text-sm text-oat-500">No recipes in this plan.</div>}
      {recipes.map((r, i) => <RecipeCard key={i} r={r} index={i} defaultOpen={!compact && i === 0} />)}
      {!compact && result.shopping_list?.length > 0 && (
        <div className="rounded-2xl border border-dashed border-butter-500/30 bg-butter-500/[0.04] p-4">
          <div className="label mb-2">🛒 Shopping list</div>
          <div className="flex flex-wrap gap-1.5">
            {result.shopping_list.map((s) => <span key={s} className="rounded-full border border-cream-300 bg-cream-200/60 px-3 py-1 text-sm text-cocoa-700">{emoji(s)} {s}</span>)}
          </div>
        </div>
      )}
    </div>
  )
}
