// `look`: the freshness to show. Packaged foods are not judged by the camera, so they show 'shelf life'.
const withLook = (rows) => rows.map((r) => ({ ...r, look: r.assessed || r.fresh_label !== 'fresh' ? r.fresh_label : null }))

async function req(path, opts = {}) {
  const r = await fetch(path, {
    headers: opts.body && !(opts.body instanceof FormData) ? { 'Content-Type': 'application/json' } : undefined,
    ...opts,
    body: opts.body && !(opts.body instanceof FormData) ? JSON.stringify(opts.body) : opts.body,
  })
  const data = await r.json().catch(() => ({}))
  if (!r.ok) throw new Error(data.error || `Request failed (${r.status})`)
  return data
}

export const api = {
  state: () => req('/api/state'),
  settings: (patch) => req('/api/settings', { method: 'POST', body: patch }),
  inventory: () => req('/api/inventory').then(withLook),
  addItem: (name, qty) => req('/api/inventory', { method: 'POST', body: { name, qty } }).then(withLook),
  itemAction: (id, action) => req(`/api/inventory/${id}/${action}`, { method: 'POST' }).then(withLook),
  addInView: () => req('/api/add-in-view', { method: 'POST' }),
  plan: () => req('/api/plan'),
  planNow: () => req('/api/plan', { method: 'POST' }),
  readRecipes: () => req('/api/plan/read'),
  report: () => req('/api/report'),
  chat: (message) => req('/api/chat', { method: 'POST', body: { message } }),
  photo: (file, useVlm) => {
    const fd = new FormData(); fd.append('file', file); fd.append('use_vlm', String(useVlm))
    return req('/api/photo', { method: 'POST', body: fd })
  },
  system: () => req('/api/system'),
}
