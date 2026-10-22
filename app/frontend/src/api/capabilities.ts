/** Paths are display/preferences only; transport uses session capabilities. */
const roots = new Map<string,string>()
const runs = new Map<string,string>()
let defaultRoot = ''
let initialization: Promise<void> | undefined
export function rememberRoot(path: string, handle: string) { roots.set(path,handle) }
export function rememberRun(run: {run_id:string;run_handle?:string;root_handle?:string;output_dir?:string}) {
  if (run.run_handle && run.root_handle) runs.set(`${run.root_handle}:${run.run_id}`,run.run_handle)
}
export async function initializeCapabilities(base: string, headers: Record<string,string>) {
  if (!initialization) initialization = (async () => {
    const response = await fetch(`${base}/api/session`,{headers})
    if (!response.ok) throw new Error('Session expired; reopen the launcher URL')
    const data = await response.json()
    for (const root of data.roots) rememberRoot(root.path,root.root_handle)
    defaultRoot = data.roots[0].root_handle
    roots.set('./runs',defaultRoot)
  })().catch(error=>{initialization=undefined;throw error})
  await initialization
}
export function rootHandle(path?: string) {
  const handle = path ? roots.get(path) : defaultRoot
  if (!handle) throw new Error('Approve this folder before using it')
  return handle
}
export function capabilityUrl(value: string) {
  const url = new URL(value,location.origin)
  if (!url.pathname.startsWith('/api/')) return value
  const path = url.searchParams.get('output_dir') || undefined
  if (path || url.pathname.startsWith('/api/runs')) {
    const root = url.searchParams.get('root_handle') || rootHandle(path)
    url.searchParams.delete('output_dir'); url.searchParams.set('root_handle',root)
    const match = url.pathname.match(/^\/api\/runs\/([^/]+)(.*)$/)
    if (match && !['preflight','events'].includes(match[1])) {
      const handle = runs.get(`${root}:${decodeURIComponent(match[1])}`)
      if (handle) url.pathname = `/api/runs/${handle}${match[2]}`
    }
    const id = url.searchParams.get('run_id')
    if (id) {
      const handle=runs.get(`${root}:${id}`)
      if (!handle) throw new Error('Refresh the run list before selecting this run')
      url.searchParams.delete('run_id');url.searchParams.set('run_handle',handle)
    }
  }
  return url.toString()
}
