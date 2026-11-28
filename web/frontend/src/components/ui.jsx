import React from 'react'
import { Loader2, X, CheckCircle2, AlertTriangle, Info } from 'lucide-react'
import { fresh, emoji } from '../lib/fresh'

export function Card({ className = '', children, ...p }) {
  return <section className={`card ${className}`} {...p}>{children}</section>
}

export function CardHeader({ icon: Icon, emoji: em, title, subtitle, right, className = '' }) {
  return (
    <div className={`flex items-start justify-between gap-3 px-5 pt-5 pb-3 ${className}`}>
      <div className="flex min-w-0 items-center gap-3">
        {(Icon || em) && (
          <div className="holo grid h-10 w-10 shrink-0 place-items-center rounded-2xl border border-cream-300 bg-cream-200/70 text-lg text-herb-500">
            {em || <Icon size={18} />}
          </div>
        )}
        <div className="min-w-0">
          <h3 className="font-display truncate text-[16px] font-semibold text-cocoa-900">{title}</h3>
          {subtitle && <p className="truncate text-xs text-oat-500">{subtitle}</p>}
        </div>
      </div>
      {right && <div className="shrink-0">{right}</div>}
    </div>
  )
}

export function Switch({ checked, onChange, label, hint, disabled }) {
  return (
    <label className={`flex cursor-pointer select-none items-center gap-2.5 ${disabled ? 'opacity-40' : ''}`} title={hint}>
      <button
        type="button" role="switch" aria-checked={checked} disabled={disabled}
        onClick={() => onChange(!checked)}
        className={`relative h-6 w-11 shrink-0 rounded-full transition ${checked ? 'bg-herb-500' : 'bg-oat-200'}`}
      >
        <span className={`absolute top-0.5 h-5 w-5 rounded-full bg-white shadow transition-all ${checked ? 'left-[22px]' : 'left-0.5'}`} />
      </button>
      {label && <span className="text-sm font-medium text-cocoa-700">{label}</span>}
    </label>
  )
}

export function Segmented({ options, value, onChange }) {
  return (
    <div className="inline-flex rounded-full border border-cream-300 bg-cream-200/70 p-1">
      {options.map((o) => (
        <button
          key={o.value} type="button" onClick={() => onChange(o.value)}
          className={`rounded-full px-3.5 py-1.5 text-xs font-semibold transition ${value === o.value ? 'bg-herb-500/15 text-herb-500 ring-1 ring-herb-500/40' : 'text-oat-600 hover:text-cocoa-900'}`}
        >
          {o.label}
        </button>
      ))}
    </div>
  )
}

export function FreshBadge({ label, className = '' }) {
  const f = fresh(label)
  return (
    <span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-semibold ${f.chip} ${className}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${f.dot}`} />{f.label}
    </span>
  )
}

export function FoodIcon({ name, label, size = 'md' }) {
  const f = fresh(label)
  const s = size === 'lg' ? 'h-12 w-12 text-2xl' : size === 'sm' ? 'h-8 w-8 text-base' : 'h-10 w-10 text-xl'
  return <div className={`holo grid shrink-0 place-items-center rounded-2xl ring-1 ring-inset ring-white/5 ${f.soft} ${s}`}>{emoji(name)}</div>
}

export function Pill({ children, tone = 'oat', pulse = false, icon: Icon }) {
  const tones = {
    oat: 'border-cream-300 bg-cream-200/70 text-cocoa-500',
    green: 'border-herb-500/30 bg-herb-500/10 text-herb-500',
    amber: 'border-carrot-500/30 bg-carrot-500/10 text-carrot-500',
    red: 'border-tomato-500/30 bg-tomato-500/10 text-tomato-400',
    blue: 'border-butter-500/30 bg-butter-500/10 text-butter-400',
  }
  return (
    <span className={`inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-3 py-1 text-xs font-semibold ${tones[tone]}`}>
      {pulse && <span className="h-1.5 w-1.5 animate-pulsedot rounded-full bg-current" />}
      {Icon && <Icon size={13} />}
      {children}
    </span>
  )
}

export function Stat({ label, value, sub, tone = 'text-cocoa-900', emoji: em, bg = 'bg-cream-50' }) {
  return (
    <div className={`card relative overflow-hidden p-5 ${bg}`}>
      {em && <div className="absolute -right-2 -top-2 text-6xl opacity-20">{em}</div>}
      <div className="label">{label}</div>
      <div className={`tabular-nums mt-2 text-4xl font-semibold tracking-tight ${tone}`}>{value}</div>
      {sub && <div className="mt-1 text-xs text-oat-500">{sub}</div>}
    </div>
  )
}

export function Empty({ emoji: em = '🥗', title, children }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-10 text-center">
      <div className="animate-bob text-4xl">{em}</div>
      <div className="font-display text-base font-semibold text-cocoa-700">{title}</div>
      {children && <div className="max-w-sm text-sm text-oat-500">{children}</div>}
    </div>
  )
}

export const Spinner = ({ size = 16, className = '' }) => <Loader2 size={size} className={`animate-spin ${className}`} />

export function Bar({ value, className = 'bg-herb-500' }) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-cream-300/60">
      <div className={`h-full rounded-full transition-all duration-500 ${className}`} style={{ width: `${Math.max(0, Math.min(100, value * 100))}%` }} />
    </div>
  )
}

const TOAST_ICON = { success: CheckCircle2, error: AlertTriangle, info: Info }
const TOAST_TONE = { success: 'text-herb-500', error: 'text-tomato-400', info: 'text-butter-400' }

export function Toasts({ items, onClose }) {
  return (
    <div className="pointer-events-none fixed bottom-5 right-5 z-50 flex w-[360px] max-w-[calc(100vw-2.5rem)] flex-col gap-2">
      {items.map((t) => {
        const Icon = TOAST_ICON[t.tone] || Info
        return (
          <div key={t.id} className="pointer-events-auto flex animate-rise items-start gap-3 rounded-2xl border border-cream-300 bg-cream-50/95 px-4 py-3 shadow-lift backdrop-blur-xl">
            <Icon size={18} className={`mt-0.5 shrink-0 ${TOAST_TONE[t.tone] || ''}`} />
            <div className="min-w-0 flex-1 text-sm font-medium text-cocoa-700">{t.text}</div>
            <button onClick={() => onClose(t.id)} className="text-oat-400 hover:text-cocoa-700"><X size={15} /></button>
          </div>
        )
      })}
    </div>
  )
}
