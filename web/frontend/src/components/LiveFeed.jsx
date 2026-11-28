import React from 'react'
import { Loader2 } from 'lucide-react'
import { useStore, frameStore, statusStore } from '../lib/store'
import { fresh, title, daysText, emoji } from '../lib/fresh'

// The camera picture as a heads-up display: neon frame, moving scan line, and glowing corner brackets
// with a data tag on every food item. Boxes are drawn by the browser, so they stay crisp.
export default function LiveFeed({ cameraOn }) {
  const f = useStore(frameStore)
  const st = useStore(statusStore)

  if (!cameraOn) return <Placeholder em="📷" title="Camera offline" text="Switch the camera on and hold your food in front of it." />
  if (st.camera_error && !f) return <Placeholder em="🛰️" title="No camera signal" text={st.camera_error} />
  if (!f) return <Placeholder em="🍳" spin title="Booting vision system" text="Loading the detector… the first time takes a few seconds." />

  return (
    <div className="relative rounded-[26px] p-[1.5px]" style={{ background: 'linear-gradient(135deg, rgba(156,255,61,.7), rgba(46,230,255,.35) 40%, rgba(255,61,110,.55))' }}>
      <div className="relative w-full overflow-hidden rounded-[25px] bg-black" style={{ aspectRatio: `${f.w} / ${f.h}` }}>
        <img src={f.url} alt="Live camera" className="absolute inset-0 h-full w-full select-none object-cover" draggable={false} />
        {/* HUD layers */}
        <div className="pointer-events-none absolute inset-0" style={{ background: 'linear-gradient(rgba(46,230,255,.05) 1px, transparent 1px) 0 0 / 100% 4px' }} />
        <div className="pointer-events-none absolute inset-x-0 h-24 animate-scan scanline opacity-60" />
        <div className="pointer-events-none absolute inset-0 shadow-[inset_0_0_120px_rgba(0,0,0,.65)]" />
        <Corners />

        <div className="pointer-events-none absolute inset-0">
          {[...f.dets].sort((a, b) => a.conf - b.conf).map((d, i) => <Box key={i} d={d} W={f.w} H={f.h} />)}
        </div>

        <div className="pointer-events-none absolute left-4 top-4 flex items-center gap-2 font-mono">
          <span className="inline-flex items-center gap-1.5 rounded-md border border-tomato-500/60 bg-black/60 px-2.5 py-1 text-[10.5px] font-bold tracking-[0.2em] text-tomato-400 backdrop-blur">
            <span className="h-1.5 w-1.5 animate-pulsedot rounded-full bg-tomato-500 shadow-[0_0_8px_#ff3d6e]" /> LIVE
          </span>
          <span className="rounded-md border border-butter-500/40 bg-black/60 px-2.5 py-1 text-[10.5px] font-semibold tracking-wider text-butter-400 backdrop-blur">
            {f.fps.toFixed(1)} FPS · {String(f.device).toUpperCase()}
          </span>
          <span className="hidden rounded-md border border-herb-500/40 bg-black/60 px-2.5 py-1 text-[10.5px] font-semibold tracking-wider text-herb-500 backdrop-blur sm:inline">
            {f.dets.length} OBJECTS
          </span>
        </div>

        <div className="pointer-events-none absolute bottom-4 left-4 flex flex-wrap gap-1.5 font-mono">
          {['fresh', 'aging', 'spoiled', null].map((k) => (
            <span key={String(k)} className="inline-flex items-center gap-1.5 rounded-md border border-white/10 bg-black/60 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-cocoa-700 backdrop-blur">
              <span className="h-2 w-2 rounded-sm" style={{ background: fresh(k).hex, boxShadow: `0 0 8px ${fresh(k).hex}` }} />{k ? fresh(k).label : 'Packaged'}
            </span>
          ))}
        </div>
      </div>
    </div>
  )
}

function Corners() {
  const c = 'absolute h-7 w-7 border-butter-400/80'
  return (
    <div className="pointer-events-none absolute inset-3">
      <span className={`${c} left-0 top-0 rounded-tl-lg border-l-2 border-t-2`} />
      <span className={`${c} right-0 top-0 rounded-tr-lg border-r-2 border-t-2`} />
      <span className={`${c} bottom-0 left-0 rounded-bl-lg border-b-2 border-l-2`} />
      <span className={`${c} bottom-0 right-0 rounded-br-lg border-b-2 border-r-2`} />
    </div>
  )
}

function Box({ d, W, H }) {
  const [x1, y1, x2, y2] = d.box
  const c = fresh(d.fresh)
  const left = (x1 / W) * 100, top = (y1 / H) * 100
  const width = ((x2 - x1) / W) * 100, height = ((y2 - y1) / H) * 100
  const below = top < 16
  const L = 'min(18px, 30%)'
  const glow = `drop-shadow(0 0 6px ${c.hex})`
  const corner = (pos) => <span className="absolute" style={{ width: L, height: L, ...pos, borderColor: c.hex, filter: glow }} />
  return (
    <div className="absolute transition-all duration-100" style={{ left: `${left}%`, top: `${top}%`, width: `${width}%`, height: `${height}%` }}>
      <div className="absolute inset-0 rounded-md" style={{ background: `${c.hex}14`, border: `1px solid ${c.hex}55` }} />
      {corner({ left: -2, top: -2, borderTopWidth: 3, borderLeftWidth: 3, borderTopLeftRadius: 6 })}
      {corner({ right: -2, top: -2, borderTopWidth: 3, borderRightWidth: 3, borderTopRightRadius: 6 })}
      {corner({ left: -2, bottom: -2, borderBottomWidth: 3, borderLeftWidth: 3, borderBottomLeftRadius: 6 })}
      {corner({ right: -2, bottom: -2, borderBottomWidth: 3, borderRightWidth: 3, borderBottomRightRadius: 6 })}
      {/* data tag */}
      <div className={`absolute left-0 ${below ? 'top-full mt-2' : 'bottom-full mb-2'} flex min-w-max items-center gap-2 rounded-lg border bg-black/75 py-1 pl-1 pr-2.5 backdrop-blur-md`}
           style={{ borderColor: `${c.hex}88`, boxShadow: `0 0 16px -4px ${c.hex}` }}>
        <span className="grid h-7 w-7 place-items-center rounded-md text-base" style={{ background: `${c.hex}22` }}>{emoji(d.name)}</span>
        <div className="font-mono">
          <div className="flex items-center gap-2 text-[11.5px] font-bold uppercase leading-tight tracking-wide text-cocoa-900">
            {title(d.name)} <span style={{ color: c.hex }}>{Math.round(d.conf * 100)}%</span>
          </div>
          <div className="text-[9.5px] font-semibold uppercase leading-tight tracking-wider" style={{ color: c.hex }}>
            {d.fresh ? c.label : 'Shelf life'} · {daysText(d.days, d.fresh)}
          </div>
          {d.score != null && (
            <div className="mt-0.5 h-[3px] w-full overflow-hidden rounded-full bg-white/10">
              <div className="h-full rounded-full" style={{ width: `${d.score * 100}%`, background: c.hex, boxShadow: `0 0 6px ${c.hex}` }} />
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

function Placeholder({ em, title, text, spin }) {
  return (
    <div className="relative rounded-[26px] p-[1.5px]" style={{ background: 'linear-gradient(135deg, rgba(156,255,61,.5), rgba(46,230,255,.25) 40%, rgba(255,61,110,.4))' }}>
      <div className="relative grid aspect-video w-full place-items-center overflow-hidden rounded-[25px] bg-cream-100">
        <div className="pointer-events-none absolute inset-x-0 h-24 animate-scan scanline opacity-40" />
        <Corners />
        <div className="relative flex max-w-md flex-col items-center gap-3 px-6 text-center">
          <div className="holo relative text-5xl">{em}{spin && <Loader2 size={18} className="absolute -right-5 -top-1 animate-spin text-herb-500" />}</div>
          <div className="font-mono text-sm font-bold uppercase tracking-[0.2em] text-butter-400">{title}</div>
          <div className="text-sm leading-relaxed text-oat-600">{text}</div>
        </div>
      </div>
    </div>
  )
}
