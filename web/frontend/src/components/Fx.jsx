import React, { useEffect, useRef, useState } from 'react'
import { voice } from '../lib/voice'

// Rotating holographic rings (boot screen and camera reticle).
export function HoloRings({ size = 320, progress = null, className = '' }) {
  const C = 2 * Math.PI * 88
  return (
    <svg viewBox="0 0 200 200" className={`absolute ${className}`} style={{ width: size, height: size }}>
      <defs>
        <linearGradient id="hr-g" x1="0" x2="1" y1="0" y2="1">
          <stop offset="0" stopColor="#9cff3d" /><stop offset=".5" stopColor="#2ee6ff" /><stop offset="1" stopColor="#ff3d6e" />
        </linearGradient>
      </defs>
      <g className="origin-center animate-spin-slow" style={{ transformBox: 'fill-box' }}>
        <circle cx="100" cy="100" r="96" fill="none" stroke="#2ee6ff" strokeOpacity=".35" strokeWidth=".6" className="ring-dash" />
        {[0, 90, 180, 270].map((a) => <rect key={a} x="99" y="1.5" width="2" height="7" fill="#2ee6ff" transform={`rotate(${a} 100 100)`} />)}
      </g>
      <g className="origin-center animate-spin-rev" style={{ transformBox: 'fill-box' }}>
        <circle cx="100" cy="100" r="80" fill="none" stroke="url(#hr-g)" strokeWidth="1.4" strokeDasharray="60 22 6 22" strokeLinecap="round" opacity=".85" />
      </g>
      {progress != null && (
        <circle cx="100" cy="100" r="88" fill="none" stroke="url(#hr-g)" strokeWidth="2.4" strokeLinecap="round"
                strokeDasharray={`${C * progress} ${C}`} transform="rotate(-90 100 100)" style={{ transition: 'stroke-dasharray .5s', filter: 'drop-shadow(0 0 4px #2ee6ff)' }} />
      )}
      <g className="origin-center animate-spin-fast" style={{ transformBox: 'fill-box' }}>
        <circle cx="100" cy="100" r="66" fill="none" stroke="#9cff3d" strokeOpacity=".5" strokeWidth=".8" strokeDasharray="2 6" />
      </g>
    </svg>
  )
}

// The AI core: a glowing orb that pulses faster while the system is speaking.
export function Orb({ size = 40 }) {
  const [speaking, setSpeaking] = useState(voice.speaking)
  useEffect(() => voice.subscribe(() => setSpeaking(voice.speaking)), [])
  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }} title={speaking ? 'AI core speaking' : 'AI core idle'}>
      <div className={`absolute inset-0 rounded-full ${speaking ? 'animate-orb-fast' : 'animate-orb'}`}
           style={{ background: 'radial-gradient(circle at 35% 30%, #e9fff0, #9cff3d 28%, #2ee6ff 62%, #0b2a3a 100%)',
                    boxShadow: `0 0 ${speaking ? 34 : 18}px ${speaking ? 6 : 2}px rgba(46,230,255,.55), inset 0 0 12px rgba(255,255,255,.4)` }} />
      <div className="absolute -inset-1.5 rounded-full border border-butter-500/40 animate-spin-slow" style={{ borderStyle: 'dashed' }} />
    </div>
  )
}

// Slow particle network behind the whole app.
export function Backdrop() {
  const ref = useRef()
  useEffect(() => {
    const cv = ref.current, ctx = cv.getContext('2d')
    let raf, w, h, last = 0
    const dpr = Math.min(2, devicePixelRatio)
    const P = Array.from({ length: 46 }, () => ({ x: Math.random(), y: Math.random(), vx: (Math.random() - 0.5) * 0.00025, vy: (Math.random() - 0.5) * 0.00025 }))
    const resize = () => { w = cv.width = innerWidth * dpr; h = cv.height = innerHeight * dpr }
    resize(); addEventListener('resize', resize)
    const draw = (t) => {
      raf = requestAnimationFrame(draw)
      if (t - last < 33 || document.hidden) return          // ~30 fps, nothing when the tab is hidden
      last = t
      ctx.clearRect(0, 0, w, h)
      for (const p of P) {
        p.x = (p.x + p.vx + 1) % 1; p.y = (p.y + p.vy + 1) % 1
      }
      for (let i = 0; i < P.length; i++) for (let j = i + 1; j < P.length; j++) {
        const dx = (P[i].x - P[j].x) * w, dy = (P[i].y - P[j].y) * h, d = Math.hypot(dx, dy)
        if (d < 170 * dpr) {
          ctx.strokeStyle = `rgba(46,230,255,${0.12 * (1 - d / (170 * dpr))})`; ctx.lineWidth = dpr
          ctx.beginPath(); ctx.moveTo(P[i].x * w, P[i].y * h); ctx.lineTo(P[j].x * w, P[j].y * h); ctx.stroke()
        }
      }
      for (const p of P) { ctx.fillStyle = 'rgba(156,255,61,.55)'; ctx.beginPath(); ctx.arc(p.x * w, p.y * h, 1.3 * dpr, 0, 6.283); ctx.fill() }
    }
    raf = requestAnimationFrame(draw)
    return () => { cancelAnimationFrame(raf); removeEventListener('resize', resize) }
  }, [])
  return <canvas ref={ref} className="pointer-events-none fixed inset-0 -z-0 h-full w-full opacity-70" />
}

// Circular gauge (confidence, freshness).
export function Gauge({ value = 0, color = '#9cff3d', size = 42, children }) {
  const r = 16, C = 2 * Math.PI * r
  return (
    <div className="relative grid shrink-0 place-items-center" style={{ width: size, height: size }}>
      <svg viewBox="0 0 40 40" className="absolute inset-0 -rotate-90">
        <circle cx="20" cy="20" r={r} fill="none" stroke="rgba(255,255,255,.08)" strokeWidth="3" />
        <circle cx="20" cy="20" r={r} fill="none" stroke={color} strokeWidth="3" strokeLinecap="round"
                strokeDasharray={`${C * Math.max(0, Math.min(1, value))} ${C}`} style={{ filter: `drop-shadow(0 0 3px ${color})`, transition: 'stroke-dasharray .4s' }} />
      </svg>
      <div className="relative text-base">{children}</div>
    </div>
  )
}
