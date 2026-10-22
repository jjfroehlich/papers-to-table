import { afterEach, expect, test, vi } from 'vitest'
afterEach(() => { vi.unstubAllGlobals(); vi.useRealTimers(); sessionStorage.clear(); vi.resetModules() })
test('fragment removal and authenticated uploads', async () => {
  history.replaceState(null, '', '/#session=test-session')
  const fetch = vi.fn().mockImplementation(async (url: string) => new Response(url.endsWith('/api/session') ? JSON.stringify({roots:[{path:'./runs',root_handle:'root'}]}) : '{}')); vi.stubGlobal('fetch', fetch)
  const { sessionFetch } = await import('./session')
  expect(location.hash).toBe('')
  const body = new FormData(); body.append('file', new Blob(['test']), 'test.txt')
  await sessionFetch('/api/upload', { method: 'POST', body })
  expect(fetch.mock.calls[1][1].headers.get('Authorization')).toBe('Bearer test-session')
  expect(fetch.mock.calls[1][1].body).toBe(body)
})
test('authenticated streams reconnect and close', async () => {
  vi.useFakeTimers(); sessionStorage.setItem('papersToTable.session', 'stream-session')
  const fetch = vi.fn().mockImplementation(async (url: string) => new Response(url.endsWith('/api/session') ? JSON.stringify({roots:[{path:'./runs',root_handle:'root'}]}) : 'event: progress\ndata: {"ok":true}\n\n'))
  vi.stubGlobal('fetch', fetch)
  const { SessionEventSource } = await import('./session')
  const stream = new SessionEventSource('/api/events')
  const received = vi.fn(); stream.addEventListener('progress', received)
  await vi.advanceTimersByTimeAsync(0); expect(received).toHaveBeenCalledTimes(1)
  await vi.advanceTimersByTimeAsync(1000); expect(received).toHaveBeenCalledTimes(2)
  expect(fetch.mock.calls[1][1].headers.get('Authorization')).toBe('Bearer stream-session')
  stream.close(); await vi.advanceTimersByTimeAsync(2000); expect(fetch).toHaveBeenCalledTimes(3)
})

test('conflicting mutations retain unsaved requests without automatic retry', async () => {
  const fetch=vi.fn().mockImplementation(async (url: string) => new Response(url.endsWith('/api/session') ? JSON.stringify({roots:[{path:'./runs',root_handle:'root'}]}) : JSON.stringify({detail:'conflict'}), {status:url.endsWith('/api/session') ? 200 : 409}))
  vi.stubGlobal('fetch',fetch)
  const notify=vi.fn();window.addEventListener('review-conflict',notify)
  try {
    const {sessionFetch}=await import('./session')
    const body=JSON.stringify({decision:'accepted'})
    const response=await sessionFetch('/api/runs/handle/proposals/p/decision',{method:'POST',body})
    expect(response.status).toBe(409)
    expect(JSON.parse(sessionStorage.getItem('papersToTable.unsavedReview')!)[0].body).toBe(body)
    expect(notify).toHaveBeenCalledTimes(1)
    expect(fetch).toHaveBeenCalledTimes(2)
  } finally {window.removeEventListener('review-conflict',notify)}
})
