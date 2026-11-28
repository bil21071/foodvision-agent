// One WebSocket for everything live: binary = video frame + boxes, text = events and status.
import { frameStore, inViewStore, statusStore } from './store'

export function connectLive(onEvents) {
  let ws, closed = false, retry = 0, lastInView = 0, prevUrl = null
  const dec = new TextDecoder()

  const open = () => {
    const proto = location.protocol === 'https:' ? 'wss' : 'ws'
    ws = new WebSocket(`${proto}://${location.host}/ws`)
    ws.binaryType = 'arraybuffer'
    ws.onopen = () => { retry = 0; statusStore.set({ ...statusStore.get(), connected: true }) }
    ws.onmessage = (m) => {
      if (typeof m.data === 'string') {
        const d = JSON.parse(m.data)
        if (d.type === 'status') {
          statusStore.set({ ...statusStore.get(), ...d, connected: true })
          if (d.stable) inViewStore.set(d.stable)
        } else if (d.type === 'events') onEvents(d.events)
        return
      }
      const buf = m.data
      const n = new DataView(buf).getUint32(0)
      const header = JSON.parse(dec.decode(new Uint8Array(buf, 4, n)))
      const url = URL.createObjectURL(new Blob([new Uint8Array(buf, 4 + n)], { type: 'image/jpeg' }))
      const old = prevUrl
      prevUrl = url
      if (old) setTimeout(() => URL.revokeObjectURL(old), 500)   // free the previous frame: no build-up
      frameStore.set({ url, ...header })
      const now = performance.now()
      if (now - lastInView > 500) { lastInView = now; inViewStore.set(header.stable) }
    }
    ws.onclose = () => {
      statusStore.set({ ...statusStore.get(), connected: false })
      if (!closed) setTimeout(open, Math.min(4000, 500 * 2 ** retry++))
    }
  }
  open()
  return () => { closed = true; ws && ws.close() }
}
