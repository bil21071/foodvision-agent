import React, { useState } from 'react'
import { Plus, Sparkles, ArrowRight, Camera, Cpu, ScanLine, Boxes, Refrigerator, AlarmClock } from 'lucide-react'
import LiveFeed from '../components/LiveFeed'
import { Switch, Segmented, Spinner } from '../components/ui'
import { PlanStatus, PlanResult } from '../components/Plan'
import { Orb, Gauge } from '../components/Fx'
import { useStore, inViewStore, frameStore, statusStore } from '../lib/store'
import { api } from '../lib/api'
import { fresh, title, daysText, daysTone, emoji } from '../lib/fresh'

// Command centre: telemetry on top, vision log on the left, the camera in the middle, the AI core on the right.
export default function LivePage({ app }) {
  const { settings, setSetting, detectors, inventory, plan, toast, go, readRecipes } = app
  const [adding, setAdding] = useState(false)
  const [planning, setPlanning] = useState(false)
  const useToday = inventory.filter((r) => r.days_left <= 1)

  const addNow = async () => {
    setAdding(true)
    try { const r = await api.addInView(); toast(r.message, r.added.length ? 'success' : 'info') }
    catch (e) { toast(e.message, 'error') } finally { setAdding(false) }
  }
  const planNow = async () => {
    setPlanning(true)
    try { const r = await api.planNow(); if (!r.started) toast('The AI chef is already working on a plan.', 'info') }
    catch (e) { toast(e.message, 'error') } finally { setPlanning(false) }
  }

  return (
    <div className="space-y-5">
      <Telemetry cameraOn={settings.camera_on} pantry={inventory.length} urgent={useToday.length} />

      <div className="grid gap-5 xl:grid-cols-12">
        {/* vision log */}
        <Panel className="order-2 xl:order-1 xl:col-span-3" code="01" title="Vision log" icon={ScanLine}
               right={<button onClick={addNow} disabled={!settings.camera_on || adding} className="btn-primary !px-3 !py-1 text-[11px]">{adding ? <Spinner size={12} /> : <Plus size={13} />} Add</button>}>
          <InView />
        </Panel>

        {/* camera */}
        <div className="order-1 min-w-0 space-y-3 xl:order-2 xl:col-span-6">
          <div className="flex flex-wrap items-center gap-x-5 gap-y-2 rounded-2xl border border-cream-300/70 bg-black/30 px-4 py-2.5 backdrop-blur-xl">
            <Switch checked={settings.camera_on} onChange={(v) => setSetting({ camera_on: v })} label="Camera" />
            <Switch checked={settings.auto_add} onChange={(v) => setSetting({ auto_add: v })} label="Auto-add" hint="Items steadily in view for 1.5 s are added by themselves" />
            <Switch checked={settings.auto_plan} onChange={(v) => setSetting({ auto_plan: v })} label="Auto-plan" hint="Plans recipes in the background when new items arrive" />
            <div className="flex w-full flex-wrap items-center gap-2 sm:ml-auto sm:w-auto">
              <select value={settings.camera_index} onChange={(e) => setSetting({ camera_index: Number(e.target.value) })}
                      className="input !w-auto !rounded-full !py-1 font-mono text-[11px]" title="0 = built-in camera; 1 or 2 = iPhone (Continuity Camera) or USB">
                {[0, 1, 2, 3].map((i) => <option key={i} value={i}>{i === 0 ? 'CAM 0 · BUILT-IN' : `CAM ${i}`}</option>)}
              </select>
              {detectors.length > 1 && (
                <Segmented value={settings.detector} onChange={(v) => setSetting({ detector: v })}
                           options={detectors.map((d) => ({ value: d, label: d.startsWith('accurate') ? 'v8s' : d.startsWith('fast') ? 'v8n' : d.replace('YOLO', '') }))} />
              )}
            </div>
          </div>
          <LiveFeed cameraOn={settings.camera_on} />
        </div>

        {/* AI core */}
        <div className="order-3 min-w-0 space-y-5 xl:col-span-3">
          <Panel code="02" title="AI core" icon={Cpu}>
            <div className="flex items-center gap-4">
              <Orb size={58} />
              <div className="min-w-0">
                <div className="font-orbit text-[13px] font-bold text-cocoa-900">FOODVISION AI</div>
                <div className="mt-0.5 text-xs text-oat-600">{inventory.length ? `Monitoring ${inventory.length} item${inventory.length > 1 ? 's' : ''} in your kitchen` : 'Waiting for food in view'}</div>
              </div>
            </div>
            <div className={`mt-4 rounded-2xl border p-3.5 ${useToday.length ? 'border-tomato-500/40 bg-tomato-500/10' : 'border-herb-500/25 bg-herb-500/[0.06]'}`}>
              <div className={`flex items-center gap-2 font-mono text-[10.5px] font-bold uppercase tracking-[0.18em] ${useToday.length ? 'text-tomato-400' : 'text-herb-500'}`}>
                <AlarmClock size={13} /> {useToday.length ? 'Priority alert · use today' : 'All items stable'}
              </div>
              {useToday.length > 0 ? (
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {useToday.map((r) => <span key={r.id} className="rounded-full bg-tomato-500/15 px-2.5 py-1 text-xs font-semibold text-tomato-400 ring-1 ring-inset ring-tomato-500/40">{emoji(r.name)} {title(r.name)}</span>)}
                </div>
              ) : <p className="mt-1 text-xs text-oat-600">Nothing is down to its last day.</p>}
            </div>
          </Panel>

          <Panel code="03" title="Recipe engine" icon={Sparkles}
                 right={<button onClick={planNow} disabled={planning} className="btn-primary !px-3 !py-1 text-[11px]">{planning ? <Spinner size={12} /> : <Sparkles size={12} />} Plan</button>}>
            <div className="space-y-3">
              <PlanStatus autoPlan={settings.auto_plan} />
              {plan ? <PlanResult result={plan} compact onRead={readRecipes} /> : <p className="text-xs text-oat-600">No plan yet. The AI chef reads it out when it is ready.</p>}
              {plan && <button onClick={() => go('recipes')} className="inline-flex items-center gap-1 font-mono text-[11px] font-semibold uppercase tracking-wider text-herb-500 hover:text-herb-400">Open recipes <ArrowRight size={13} /></button>}
            </div>
          </Panel>
        </div>
      </div>

      <PantryStream inventory={inventory} go={go} />
    </div>
  )
}

function Panel({ code, title, icon: Icon, right, children, className = '' }) {
  return (
    <section className={`card min-w-0 p-4 ${className}`}>
      <div className="mb-3 flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <span className="font-mono text-[10px] font-bold text-butter-400">[{code}]</span>
          {Icon && <Icon size={14} className="text-herb-500" />}
          <h3 className="font-orbit text-[12px] font-bold uppercase text-cocoa-900">{title}</h3>
        </div>
        {right}
      </div>
      {children}
    </section>
  )
}

function Telemetry({ cameraOn, pantry, urgent }) {
  const f = useStore(frameStore)
  const st = useStore(statusStore)
  const inView = useStore(inViewStore) || []
  const live = cameraOn && st.connected && !st.camera_error && f
  const tiles = [
    { k: 'Vision', v: live ? 'LIVE' : cameraOn ? 'BOOT' : 'OFF', icon: Camera, c: live ? '#9cff3d' : '#ffae1f' },
    { k: 'Frame rate', v: live ? f.fps.toFixed(1) : '--', unit: 'FPS', icon: Cpu, c: '#2ee6ff' },
    { k: 'Objects', v: live ? f.dets.length : 0, icon: ScanLine, c: '#2ee6ff' },
    { k: 'In view', v: inView.length, icon: Boxes, c: '#9cff3d' },
    { k: 'Pantry', v: pantry, icon: Refrigerator, c: '#eaf3ff' },
    { k: 'Use today', v: urgent, icon: AlarmClock, c: urgent ? '#ff3d6e' : '#9cff3d' },
  ]
  return (
    <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
      {tiles.map((t) => (
        <div key={t.k} className="relative overflow-hidden rounded-2xl border border-cream-300/70 bg-black/30 px-4 py-3 backdrop-blur-xl">
          <div className="absolute inset-x-0 top-0 h-px" style={{ background: `linear-gradient(90deg, transparent, ${t.c}, transparent)` }} />
          <div className="flex items-center justify-between font-mono text-[9.5px] font-bold uppercase tracking-[0.2em] text-oat-500">{t.k}<t.icon size={12} /></div>
          <div className="tabular-nums mt-1 text-2xl font-bold" style={{ color: t.c, textShadow: `0 0 16px ${t.c}66` }}>
            {t.v}{t.unit && <span className="ml-1 text-[11px] text-oat-500">{t.unit}</span>}
          </div>
        </div>
      ))}
    </div>
  )
}

function InView() {
  const items = useStore(inViewStore) || []
  if (!items.length) return (
    <div className="grid place-items-center rounded-2xl border border-dashed border-cream-300 px-3 py-10 text-center">
      <div className="holo text-3xl animate-bob">🔍</div>
      <div className="mt-2 font-mono text-[10.5px] uppercase tracking-[0.2em] text-butter-400">Scanning…</div>
      <div className="mt-1 text-xs text-oat-600">Hold food in front of the camera.</div>
    </div>
  )
  return (
    <div className="space-y-2">
      {items.map((i) => {
        const f = fresh(i.fresh)
        return (
          <div key={i.name} className="flex items-center gap-3 rounded-2xl border border-cream-300/70 bg-cream-200/40 px-2.5 py-2 animate-fadeup">
            <Gauge value={i.conf} color={f.hex}>{emoji(i.name)}</Gauge>
            <div className="min-w-0 flex-1">
              <div className="truncate text-sm font-bold text-cocoa-900">{title(i.name)} <span className="tabular-nums text-xs font-semibold text-oat-500">×{i.qty}</span></div>
              <div className="truncate font-mono text-[10px] font-semibold uppercase tracking-wider" style={{ color: f.hex }}>{i.fresh ? f.label : 'Shelf life'} · {daysText(i.days, i.fresh)}</div>
            </div>
            <span className="tabular-nums text-[11px] font-bold" style={{ color: f.hex }}>{Math.round(i.conf * 100)}%</span>
          </div>
        )
      })}
    </div>
  )
}

function PantryStream({ inventory, go }) {
  return (
    <section className="card p-4">
      <div className="mb-3 flex items-center justify-between">
        <div className="flex items-center gap-2"><span className="font-mono text-[10px] font-bold text-butter-400">[04]</span>
          <h3 className="font-orbit text-[12px] font-bold uppercase text-cocoa-900">Pantry stream</h3>
          <span className="font-mono text-[10px] text-oat-500">· eat-first order</span></div>
        <button onClick={() => go('inventory')} className="font-mono text-[11px] font-semibold uppercase tracking-wider text-herb-500 hover:text-herb-400">Open kitchen →</button>
      </div>
      {inventory.length === 0 ? <p className="text-xs text-oat-600">Your pantry is empty. Items appear here as the camera adds them.</p> : (
        <div className="flex gap-3 overflow-x-auto pb-1">
          {inventory.map((r) => {
            const f = fresh(r.look)
            return (
              <div key={r.id} className="w-[170px] shrink-0 rounded-2xl border border-cream-300/70 bg-cream-200/40 p-3">
                <div className="flex items-center justify-between">
                  <span className="holo text-2xl">{emoji(r.name)}</span>
                  <span className="tabular-nums text-[10px] font-bold" style={{ color: f.hex }}>P {r.priority.toFixed(2)}</span>
                </div>
                <div className="mt-1.5 truncate text-sm font-bold text-cocoa-900">{title(r.name)} <span className="tabular-nums text-xs text-oat-500">×{Number(r.qty)}</span></div>
                <div className={`font-mono text-[10px] font-semibold uppercase tracking-wider ${daysTone(r.days_left)}`}>{daysText(r.days_left, r.look)}</div>
                <div className="mt-2 h-1 overflow-hidden rounded-full bg-white/5">
                  <div className="h-full rounded-full" style={{ width: `${Math.max(6, Math.min(100, (1 - r.priority) * 100))}%`, background: f.hex, boxShadow: `0 0 8px ${f.hex}` }} />
                </div>
              </div>
            )
          })}
        </div>
      )}
    </section>
  )
}
