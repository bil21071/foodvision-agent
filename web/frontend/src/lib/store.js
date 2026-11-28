// Tiny external store: the video frame changes ~15x a second, so only the components that
// subscribe to it re-render (not the whole app).
import { useSyncExternalStore } from 'react'

export function createStore(initial) {
  let value = initial
  const subs = new Set()
  return {
    get: () => value,
    set: (v) => { value = v; subs.forEach((f) => f()) },
    subscribe: (f) => { subs.add(f); return () => subs.delete(f) },
  }
}

export function useStore(store) {
  return useSyncExternalStore(store.subscribe, store.get, store.get)
}

export const frameStore = createStore(null)     // { url, w, h, dets, fps, device }
export const inViewStore = createStore([])      // stable items, updated twice a second
export const statusStore = createStore({ fps: 0, device: '-', camera_on: true, camera_error: null, plan: { state: 'idle' }, connected: false })
