import React, { useMemo, useState, useRef } from 'react'
import { Plus, Check, Trash2, Search, Upload, MoreHorizontal } from 'lucide-react'
import { Card, CardHeader, Segmented, Empty, FreshBadge, Spinner, Switch, Bar, FoodIcon } from '../components/ui'
import { api } from '../lib/api'
import { fresh, title, daysText, daysTone, emoji } from '../lib/fresh'

const FILTERS = [
  { value: 'all', label: 'All' }, { value: 'today', label: 'Use today' },
  { value: 'fresh', label: 'Fresh' }, { value: 'spoiled', label: 'Spoiled' },
]

export default function InventoryPage({ app }) {
  const { inventory, setInventory, toast } = app
  const [filter, setFilter] = useState('all')
  const [q, setQ] = useState('')
  const [name, setName] = useState('')
  const [qty, setQty] = useState(1)
  const [busy, setBusy] = useState(null)

  const rows = useMemo(() => inventory.filter((r) =>
    (filter === 'all' || (filter === 'today' ? r.days_left <= 1 : r.look === filter)) &&
    (!q || r.name.toLowerCase().includes(q.toLowerCase()))), [inventory, filter, q])

  const act = async (id, action) => {
    setBusy(`${id}:${action}`)
    try { setInventory(await api.itemAction(id, action)) } catch (e) { toast(e.message, 'error') } finally { setBusy(null) }
  }
  const add = async (e) => {
    e.preventDefault()
    if (!name.trim()) return
    try { setInventory(await api.addItem(name.trim(), qty)); toast(`${emoji(name.trim())} Added ${name.trim()}`, 'success'); setName(''); setQty(1) }
    catch (err) { toast(err.message, 'error') }
  }

  return (
    <div className="grid gap-6 xl:grid-cols-12">
      <Card className="min-w-0 xl:col-span-8">
        <CardHeader emoji="🧺" title="Your kitchen" subtitle="Eat-first order: fewest days left and least fresh at the top"
                    right={<Segmented options={FILTERS} value={filter} onChange={setFilter} />} />
        <div className="px-5 pb-3">
          <div className="relative">
            <Search size={16} className="absolute left-4 top-1/2 -translate-y-1/2 text-oat-400" />
            <input className="input !rounded-full !pl-11" placeholder="Search your food" value={q} onChange={(e) => setQ(e.target.value)} />
          </div>
        </div>
        {rows.length === 0 ? <Empty emoji="🧺" title="Nothing here yet">Show food to the camera on the Live page, scan a photo, or add something by hand.</Empty> : (
          <div className="grid gap-3 px-5 pb-5 md:grid-cols-2">
            {rows.map((r) => {
              const f = fresh(r.look)
              return (
                <div key={r.id} className="group relative rounded-2xl border border-cream-300 bg-cream-200/40 p-4 transition hover:border-butter-500/30 hover:bg-cream-200/70">
                  <div className="flex items-start gap-3">
                    <FoodIcon name={r.name} label={r.look} size="lg" />
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <div className="font-display truncate text-[16px] font-semibold text-cocoa-900">{title(r.name)}</div>
                        <span className="tabular-nums rounded-full bg-cream-300/70 px-2 py-0.5 text-xs font-bold text-cocoa-700">×{Number(r.qty)}</span>
                      </div>
                      <div className="mt-1 flex flex-wrap items-center gap-2">
                        <FreshBadge label={r.look} />
                        <span className={`text-xs font-semibold ${daysTone(r.days_left)}`}>{daysText(r.days_left, r.look)}</span>
                      </div>
                    </div>
                    <FreshMenu onPick={(l) => act(r.id, l)} />
                  </div>
                  <div className="mt-3">
                    <div className="mb-1 flex justify-between text-[11px] text-oat-500"><span>Eat-first priority</span><span className="tabular-nums">{r.priority.toFixed(2)}</span></div>
                    <Bar value={r.priority} className={r.priority > 0.6 ? 'bg-tomato-500' : r.priority > 0.3 ? 'bg-carrot-500' : 'bg-herb-500'} />
                  </div>
                  <div className="mt-3 flex items-center justify-between gap-2">
                    <span className="truncate text-[11px] text-oat-500">best before {r.est_expiry} · {r.source}</span>
                    <div className="flex shrink-0 gap-1.5">
                      <button onClick={() => act(r.id, 'cooked')} className="btn-ghost !px-3 !py-1 text-xs hover:!border-herb-500/40 hover:!text-herb-500">
                        {busy === `${r.id}:cooked` ? <Spinner size={12} /> : <Check size={13} />} Cooked</button>
                      <button onClick={() => act(r.id, 'discarded')} className="btn-ghost !px-3 !py-1 text-xs hover:!border-tomato-500/40 hover:!text-tomato-400">
                        {busy === `${r.id}:discarded` ? <Spinner size={12} /> : <Trash2 size={13} />} Binned</button>
                    </div>
                  </div>
                </div>
              )
            })}
          </div>
        )}
      </Card>

      <div className="min-w-0 space-y-6 xl:col-span-4">
        <Card>
          <CardHeader emoji="✍️" title="Add by hand" subtitle="For things the camera cannot see" />
          <form onSubmit={add} className="flex gap-2 px-5 pb-5">
            <input className="input flex-1" placeholder="e.g. tofu" value={name} onChange={(e) => setName(e.target.value)} />
            <input className="input !w-20" type="number" min={1} max={50} value={qty} onChange={(e) => setQty(Number(e.target.value))} />
            <button className="btn-primary !px-3" type="submit"><Plus size={16} /></button>
          </form>
        </Card>
        <PhotoUpload app={app} />
      </div>
    </div>
  )
}

function FreshMenu({ onPick }) {
  const [open, setOpen] = useState(false)
  return (
    <div className="relative">
      <button title="Correct freshness" onClick={() => setOpen(!open)} className="grid h-8 w-8 place-items-center rounded-full text-oat-400 hover:bg-cream-200 hover:text-cocoa-700"><MoreHorizontal size={16} /></button>
      {open && (
        <div className="absolute right-0 top-9 z-20 w-48 rounded-2xl border border-cream-300 bg-cream-50 p-1.5 shadow-lift" onMouseLeave={() => setOpen(false)}>
          <div className="label px-2 py-1">Correct freshness</div>
          {['fresh', 'aging', 'spoiled'].map((l) => (
            <button key={l} onClick={() => { setOpen(false); onPick(l) }} className="flex w-full items-center gap-2 rounded-xl px-2 py-1.5 text-left text-sm text-cocoa-700 hover:bg-cream-100">
              <span className={`h-2 w-2 rounded-full ${fresh(l).dot}`} />{fresh(l).label}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}

function PhotoUpload({ app }) {
  const [busy, setBusy] = useState(false)
  const [useVlm, setUseVlm] = useState(false)
  const [found, setFound] = useState(null)
  const ref = useRef()
  const upload = async (file) => {
    if (!file) return
    setBusy(true); setFound(null)
    try { const r = await api.photo(file, useVlm); setFound(r.detections); app.toast(`Found ${r.detections.length} item(s) in the photo`, 'success') }
    catch (e) { app.toast(e.message, 'error') } finally { setBusy(false); ref.current.value = '' }
  }
  return (
    <Card>
      <CardHeader emoji="📸" title="Scan a fridge photo" subtitle="Detect everything in one picture" />
      <div className="space-y-3 px-5 pb-5">
        <button onClick={() => ref.current.click()} disabled={busy}
                className="flex w-full flex-col items-center gap-2 rounded-2xl border border-dashed border-butter-500/30 bg-butter-500/[0.04] px-4 py-7 text-sm font-semibold text-oat-600 transition hover:border-herb-500/60 hover:bg-herb-500/[0.06] hover:text-herb-500">
          {busy ? <Spinner size={22} /> : <Upload size={22} />}
          {busy ? 'Looking for food…' : 'Choose a photo'}
        </button>
        <input ref={ref} type="file" accept="image/*" className="hidden" onChange={(e) => upload(e.target.files[0])} />
        <Switch checked={useVlm} onChange={setUseVlm} label="Ask LLaVA about unsure items (slow)" />
        {found && (
          <div className="flex flex-wrap gap-1.5">
            {found.length === 0 && <span className="text-sm text-oat-500">No food found.</span>}
            {found.map((d, i) => <span key={i} className={`rounded-full px-2.5 py-1 text-xs font-semibold ${fresh(d.fresh_label).chip}`}>{emoji(d.name)} {title(d.name)} {Math.round(d.conf * 100)}%</span>)}
          </div>
        )}
      </div>
    </Card>
  )
}
