import { initializeCapabilities, capabilityUrl, rememberRun } from './capabilities'
/** Launch token stays out of URLs, artifacts, and compiled configuration. */
const revisions = new Map<string,string>()
const mutations = new Map<string,Promise<unknown>>()
const key = 'papersToTable.session'
const fragment = new URLSearchParams(location.hash.slice(1))
const initial = fragment.get('session')
if (initial) {
  sessionStorage.setItem(key, initial)
  history.replaceState(null, '', location.pathname + location.search)
}
export function sessionHeaders(): Record<string, string> {
  const token = sessionStorage.getItem(key)
  return token ? { Authorization: `Bearer ${token}` } : {}
}
export async function sessionFetch(url: string, options: RequestInit = {}) {
  const headers = new Headers(options.headers)
  for (const [k, v] of Object.entries(sessionHeaders())) headers.set(k, v)
  const target = new URL(url, location.origin)
  if (target.pathname.startsWith('/api/') && target.pathname !== '/api/health') {
    await initializeCapabilities(target.origin, sessionHeaders())
    url = capabilityUrl(url)
  }
  const runKey = new URL(url,location.origin).pathname.match(/^\/api\/runs\/([^/]+)\//)?.[1]
  async function perform() {
  if (runKey && options.method === 'POST' && !headers.has('If-Match') && revisions.has(runKey)) headers.set('If-Match', revisions.get(runKey)!)
  const response = await fetch(url, { ...options, headers })
  if (runKey && response.status === 409 && options.method === 'POST') {
    const recoveryKey='papersToTable.unsavedReview'
    const saved=JSON.parse(sessionStorage.getItem(recoveryKey) || '[]')
    saved.push({run_handle:runKey,path:new URL(url,location.origin).pathname,body:options.body,revision:revisions.get(runKey),saved_at:new Date().toISOString()})
    sessionStorage.setItem(recoveryKey,JSON.stringify(saved))
    window.dispatchEvent(new Event('review-conflict'))
  }
  const revision = response.headers.get('X-Decision-Revision')
  if (runKey && revision && response.ok && (!revisions.has(runKey) || options.method === 'POST')) revisions.set(runKey,revision)
  if (response.ok && (target.pathname === '/api/runs')) {
    const data = await response.clone().json()
    for (const run of data.runs || [data]) rememberRun(run)
  }
  return response
  }
  if (runKey && options.method === 'POST') {
    const next = (mutations.get(runKey) || Promise.resolve()).then(perform,perform)
    mutations.set(runKey,next)
    return next
  }
  return perform()
}
export async function downloadAuthenticated(url: string, name?: string) {
  const response = await sessionFetch(url)
  if (!response.ok) throw new Error(`Download failed: ${response.status}`)
  const blob = URL.createObjectURL(await response.blob())
  const link = document.createElement('a')
  link.href = blob
  const disposition = response.headers.get('Content-Disposition') || ''
  const encodedName = disposition.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
  link.download = name || (encodedName ? decodeURIComponent(encodedName) : disposition.match(/filename="?([^";]+)/)?.[1]) || 'download'
  link.click()
  setTimeout(() => URL.revokeObjectURL(blob), 60000)
}
export class SessionEventSource extends EventTarget {
  onerror: (() => void) | null = null
  private controller = new AbortController()
  private closed = false
  private url: string
  constructor(url: string) { super(); this.url = url; void this.connect() }
  close() { this.closed = true; this.controller.abort() }
  private async connect() {
    while (!this.closed) {
      try {
        const response = await sessionFetch(this.url, { signal: this.controller.signal })
        if (!response.ok || !response.body) throw new Error('Event stream unavailable')
        const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
        let buffer = ''
        while (!this.closed) {
          const { value, done } = await reader.read()
          if (done) break
          buffer += value.replace(/\r/g, '')
          let end: number
          while ((end = buffer.indexOf('\n\n')) >= 0) {
            const block = buffer.slice(0, end); buffer = buffer.slice(end + 2)
            const lines = block.split('\n')
            const type = lines.find(l => l.startsWith('event:'))?.slice(6).trim() || 'message'
            const data = lines.filter(l => l.startsWith('data:')).map(l => l.slice(5).trimStart()).join('\n')
            if (data) {
              try {const payload=JSON.parse(data);for(const run of payload.runs || (payload.run ? [payload.run] : [])) rememberRun(run)} catch { /* Non-JSON event data is passed through. */ }
              this.dispatchEvent(new MessageEvent(type, { data }))
            }
          }
        }
      } catch { if (!this.closed) this.onerror?.() }
      if (!this.closed) await new Promise(resolve => setTimeout(resolve, 1000))
    }
  }
}
