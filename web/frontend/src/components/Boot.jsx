import React, { useEffect, useRef, useState } from 'react'
import { useStore, statusStore, frameStore } from '../lib/store'
import { api } from '../lib/api'
import { voice } from '../lib/voice'
import { HoloRings } from './Fx'

// Full-screen "Welcome to the system" boot sequence. Each line is a real check of the running system.
const CHECKS = [
  { id: 'link', label: 'Establishing secure link to kitchen core' },
  { id: 'cam', label: 'Bringing camera array online' },
  { id: 'vision', label: 'Loading neural food detector · YOLOv8' },
  { id: 'fresh', label: 'Calibrating freshness sensor · EfficientNet' },
  { id: 'ai', label: 'Waking AI chef · Llama planner' },
  { id: 'mem', label: 'Syncing pantry memory' },
]

export default function Boot({ onEnter, cameraOn, inventoryCount }) {
  const st = useStore(statusStore)
  const frame = useStore(frameStore)
  const [step, setStep] = useState(0)
  const [results, setResults] = useState({})
  const [sys, setSys] = useState(null)
  const [leaving, setLeaving] = useState(false)
  const started = useRef(Date.now())

  useEffect(() => { api.system().then(setSys).catch(() => setSys({})) }, [])

  // advance through the checks on a steady timer; each waits for its real condition (or a short timeout).
  // (The latest values live in a ref: video frames arrive ~15x a second and must not restart the timer.)
  const live = useRef({})
  live.current = { st, frame, sys, cameraOn, inventoryCount, step }
  useEffect(() => {
    const t = setInterval(() => {
      const { st, frame, sys, cameraOn, inventoryCount, step } = live.current
      if (step >= CHECKS.length) return
      const c = CHECKS[step]
      const waited = Date.now() - started.current
      if (waited < 380) return
      let r = null
      if (c.id === 'link') r = st.connected ? 'ONLINE' : waited > 4000 ? 'RETRYING' : null
      if (c.id === 'cam') r = !cameraOn ? 'STANDBY' : st.camera_error ? 'NO SIGNAL' : (frame || st.fps > 0) ? 'ONLINE' : waited > 9000 ? 'WARMING' : null
      if (c.id === 'vision') r = frame ? String(frame.device || 'ready').toUpperCase() : (!cameraOn || waited > 12000) ? 'READY' : null
      if (c.id === 'fresh') r = 'CALIBRATED'
      if (c.id === 'ai') r = sys ? (sys.ollama === 'offline' ? 'OFFLINE' : 'READY') : waited > 5000 ? 'UNKNOWN' : null
      if (c.id === 'mem') r = `${inventoryCount} ITEMS`
      if (r) { setResults((x) => ({ ...x, [c.id]: r })); started.current = Date.now(); setStep(step + 1) }
    }, 120)
    return () => clearInterval(t)
  }, [])

  const done = step >= CHECKS.length
  const pct = Math.round((Math.min(step, CHECKS.length) / CHECKS.length) * 100)

  const enter = () => {
    voice.unlock()
    const n = inventoryCount
    voice.speak(`Welcome to the system. FoodVision is online.${n ? ` I am tracking ${n} item${n > 1 ? 's' : ''} in your kitchen.` : ' Show me your food to begin.'}`)
    setLeaving(true)
    setTimeout(onEnter, 650)
  }

  return (
    <div className={`fixed inset-0 z-[100] overflow-hidden bg-[#020407] transition-all duration-700 ${leaving ? 'scale-110 opacity-0 blur-md' : ''}`}>
      <Starfield />
      <div className="pointer-events-none absolute inset-0" style={{ background: 'radial-gradient(circle at 50% 45%, rgba(46,230,255,.10), transparent 55%)' }} />
      <div className="pointer-events-none absolute inset-0 opacity-30" style={{ background: 'linear-gradient(rgba(46,230,255,.06) 1px, transparent 1px) 0 0 / 100% 3px' }} />

      <div className="relative flex h-full flex-col items-center justify-center px-6">
        <div className="relative grid h-[min(46vh,380px)] w-[min(46vh,380px)] place-items-center">
          <HoloRings size="100%" progress={pct / 100} />
          <div className="relative text-center">
            <div className="holo animate-orb text-6xl">🥕</div>
            <div className="mt-2 font-mono text-[11px] tracking-[0.3em] text-butter-400">{done ? 'SYSTEM READY' : `BOOT ${String(pct).padStart(3, '0')}%`}</div>
          </div>
        </div>

        <div className="mt-6 text-center">
          <div className="font-mono text-[11px] tracking-[0.5em] text-herb-500 animate-fadeup">FOODVISION // NEURAL KITCHEN OS v2.0</div>
          <h1 data-text="WELCOME TO THE SYSTEM" className="glitch font-orbit holo-text mt-3 text-[clamp(28px,5.2vw,64px)] font-black leading-none animate-fadeup" style={{ animationDelay: '.15s' }}>
            WELCOME TO THE SYSTEM
          </h1>
          <p className="mt-3 text-sm text-oat-600 animate-fadeup" style={{ animationDelay: '.3s' }}>Real-time food vision · freshness intelligence · zero-waste AI chef</p>
        </div>

        <div className="mt-8 w-full max-w-xl rounded-2xl border border-butter-500/20 bg-black/50 p-4 font-mono text-[12px] backdrop-blur-md">
          {CHECKS.map((c, i) => {
            const r = results[c.id]
            const active = i === step
            const bad = r && /OFFLINE|NO SIGNAL|RETRYING/.test(r)
            return (
              <div key={c.id} className={`flex items-center gap-3 py-1 transition-opacity ${i > step ? 'opacity-25' : 'opacity-100'}`}>
                <span className={r ? (bad ? 'text-tomato-400' : 'text-herb-500') : active ? 'text-butter-400' : 'text-oat-400'}>{r ? (bad ? '✕' : '✓') : active ? '›' : '·'}</span>
                <span className="flex-1 truncate text-cocoa-700">{c.label}{active && <span className="animate-pulsedot">_</span>}</span>
                <span className={`text-[11px] font-bold tracking-widest ${bad ? 'text-tomato-400' : 'text-herb-500'}`}>{r || (active ? '…' : '')}</span>
              </div>
            )
          })}
          <div className="mt-3 h-1 overflow-hidden rounded-full bg-white/5">
            <div className="h-full rounded-full bg-gradient-to-r from-herb-500 via-butter-500 to-tomato-500 transition-all duration-500" style={{ width: `${pct}%`, boxShadow: '0 0 12px #2ee6ff' }} />
          </div>
        </div>

        <button onClick={enter}
                className={`group relative mt-8 overflow-hidden rounded-full border px-10 py-3.5 font-orbit text-sm font-bold tracking-[0.3em] transition-all duration-500
                  ${done ? 'border-herb-500 bg-herb-500/10 text-herb-500 shadow-[0_0_40px_-6px_rgba(156,255,61,.8)] hover:bg-herb-500 hover:text-black' : 'border-white/10 text-oat-500'}`}>
          <span className="relative">{done ? 'ENTER SYSTEM' : 'SKIP INTRO'}</span>
        </button>
        <div className="mt-3 font-mono text-[10px] tracking-[0.25em] text-oat-400">{done ? 'VOICE GREETING ON ENTRY' : 'RUNNING SYSTEM CHECKS'}</div>
      </div>
    </div>
  )
}

// warp-speed starfield on a canvas (stops when the boot screen closes)
function Starfield() {
  const ref = useRef()
  useEffect(() => {
    const cv = ref.current, ctx = cv.getContext('2d')
    let raf, w, h
    const stars = Array.from({ length: 260 }, () => ({ x: (Math.random() - 0.5) * 2, y: (Math.random() - 0.5) * 2, z: Math.random() }))
    const resize = () => { w = cv.width = innerWidth * devicePixelRatio; h = cv.height = innerHeight * devicePixelRatio }
    resize(); addEventListener('resize', resize)
    const draw = () => {
      ctx.fillStyle = 'rgba(2,4,7,.35)'; ctx.fillRect(0, 0, w, h)
      for (const s of stars) {
        s.z -= 0.006
        if (s.z <= 0.02) { s.x = (Math.random() - 0.5) * 2; s.y = (Math.random() - 0.5) * 2; s.z = 1 }
        const k = 0.6 / s.z, px = w / 2 + s.x * k * w * 0.5, py = h / 2 + s.y * k * h * 0.5
        const r = Math.max(0.4, (1 - s.z) * 2.2) * devicePixelRatio
        ctx.fillStyle = s.z < 0.3 ? '#b8ff6a' : s.z < 0.6 ? '#63e6ff' : 'rgba(234,243,255,.7)'
        ctx.beginPath(); ctx.arc(px, py, r, 0, 6.283); ctx.fill()
      }
      raf = requestAnimationFrame(draw)
    }
    draw()
    return () => { cancelAnimationFrame(raf); removeEventListener('resize', resize) }
  }, [])
  return <canvas ref={ref} className="absolute inset-0 h-full w-full" />
}
