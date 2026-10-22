/** Launch token stays out of URLs, artifacts, and compiled configuration. */
let revision: string | null = null
let mutations: Promise<unknown> = Promise.resolve()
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
  async function perform() {
    if (options.method==='POST' && !headers.has('If-Match') && revision) headers.set('If-Match',revision)
    const response=await fetch(url,{...options,headers})
    const next=response.headers.get('X-Decision-Revision')
    if (response.ok && next && (!revision || options.method==='POST')) revision=next
    if (response.status===409 && options.method==='POST') {
      const saved=JSON.parse(sessionStorage.getItem('papersToTable.unsavedReview') || '[]')
      saved.push({path:url,body:options.body,revision,saved_at:new Date().toISOString()})
      sessionStorage.setItem('papersToTable.unsavedReview',JSON.stringify(saved))
      window.dispatchEvent(new Event('review-conflict'))
    }
    return response
  }
  if (options.method==='POST') {
    const next=mutations.then(perform,perform);mutations=next;return next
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
            if (data) this.dispatchEvent(new MessageEvent(type, { data }))
          }
        }
      } catch { if (!this.closed) this.onerror?.() }
      if (!this.closed) await new Promise(resolve => setTimeout(resolve, 1000))
    }
  }
}
