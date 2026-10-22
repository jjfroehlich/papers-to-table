import { guardReview } from './reviewGuard'
import { capabilityUrl, initializeCapabilities, rootHandle, rememberRoot, rememberRun } from './capabilities'
import { sessionHeaders } from './session'
import { sessionFetch, SessionEventSource, downloadAuthenticated } from './session'
const API_BASE = import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8000'

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const headers = new Headers(options?.headers)
  const hasBody = options?.body !== undefined && options?.body !== null
  if (hasBody && !(options?.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }

  const resp = await sessionFetch(`${API_BASE}${path}`, {
    headers,
    ...options,
  })
  if (!resp.ok) {
    const text = await resp.text()
    throw new Error(`API error ${resp.status}: ${text}`)
  }
  return resp.json() as Promise<T>
}

function qs(params: Record<string, string | boolean | undefined>): string {
  const pairs = Object.entries(params)
    .filter(([, v]) => v !== undefined && v !== null)
    .map(([k, v]) => `${encodeURIComponent(k)}=${encodeURIComponent(v!)}`)
  return pairs.length ? `?${pairs.join('&')}` : ''
}

const approvedInputs = new Map<string,string>()
export const api = {
  rerunSelected: async (runId: string, proposalIds: string[], outputDir: string, configPath?: string) => {
    const result = await request<import('../types').RunData>(`/api/runs/${runId}/rerun${qs({ output_dir: outputDir })}`, {
      method: 'POST', body: JSON.stringify({ proposal_ids: proposalIds, config_path: configPath || undefined }),
    })
    rememberRun(result)
    return result
  },
  health: () => request<{ status: string }>('/api/health'),

  resolveRunsDirectory: async (path?: string, browse = false) => {
    const prepared = await request<{status:string;path?:string;approval_token?:string}>('/api/runs-directory', {
      method:'POST', body:JSON.stringify({path,browse}),
    })
    if (prepared.status === 'cancelled' || !prepared.path) return prepared
    if (!window.confirm(`Allow this session to read and write runs in this folder?\n${prepared.path}`)) return {status:'cancelled',path:null}
    const approved = await request<{status:string;path:string;root_handle:string}>('/api/runs-directory', {
      method:'POST',body:JSON.stringify({approval_token:prepared.approval_token}),
    })
    rememberRoot(approved.path,approved.root_handle)
    return approved
  },

  listRuns: (outputDir?: string) => {
    const params = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<import('../types').ListRunsResponse>(`/api/runs${params}`)
  },

  getRun: (runId: string, outputDir?: string) => {
    const params = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<import('../types').RunData>(`/api/runs/${runId}${params}`)
  },

  getRunConfig: (runId: string, outputDir?: string) => {
    const params = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<Record<string, unknown>>(`/api/runs/${runId}/config${params}`)
  },

  getRunInputs: (runId: string, outputDir?: string) => {
    const params = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<import('../types').InputSummary>(`/api/runs/${runId}/inputs${params}`)
  },

  preflightRun: async (req: import('../types').CreateRunRequest) => {
    await initializeCapabilities(API_BASE,sessionHeaders())
    const body = { ...req, output_dir:undefined, root_handle:rootHandle(req.output_dir) }
    const approval=await request<{approval_token:string;inputs:{source:string;size:number}[]}>('/api/input-approval',{method:'POST',body:JSON.stringify(body)})
    if (!window.confirm('Approve copying these inputs for this session?\n'+approval.inputs.map(i=>i.source).join('\n'))) throw new Error('Input approval cancelled')
    const granted=await request<{input_handle:string}>('/api/input-approval/confirm',{method:'POST',body:JSON.stringify({approval_token:approval.approval_token})})
    approvedInputs.set(JSON.stringify(req),granted.input_handle)
    return request<import('../types').RunPreflight>('/api/runs/preflight',{method:'POST',body:JSON.stringify({...body,...granted})})
  },
  createRun: async (req: import('../types').CreateRunRequest) => {
    const input_handle=approvedInputs.get(JSON.stringify(req))
    if (!input_handle) throw new Error('Run preflight and approve the inputs before starting')
    return request<import('../types').CreateRunResponse>('/api/runs',{method:'POST',body:JSON.stringify({...req,output_dir:undefined,root_handle:rootHandle(req.output_dir),input_handle})})
  },

  stageInputFiles: async (
    kind: 'table_path' | 'schema_path' | 'pdf_dir',
    files: File[],
    outputDir = './runs'
  ) => {
    const form = new FormData()
    form.append('kind', kind)
    await initializeCapabilities(API_BASE,sessionHeaders())
    form.append('root_handle', rootHandle(outputDir))
    for (const file of files) {
      form.append('files', file)
    }
    const resp = await sessionFetch(`${API_BASE}/api/staged-inputs`, {
      method: 'POST',
      body: form,
    })
    if (!resp.ok) {
      const text = await resp.text()
      throw new Error(`API error ${resp.status}: ${text}`)
    }
    return resp.json() as Promise<import('../types').StagedInputResponse>
  },

  // Proposals
  listProposals: (
    runId: string,
    params?: {
      row_id?: string
      column_name?: string
      decision?: string
      match_status?: string
      evidence_status?: string
      reviewable_only?: boolean
      output_dir?: string
    }
  ) => {
    const q = qs({
      output_dir: params?.output_dir,
      row_id: params?.row_id,
      column_name: params?.column_name,
      decision: params?.decision,
      match_status: params?.match_status,
      evidence_status: params?.evidence_status,
      reviewable_only: params?.reviewable_only,
    })
    return request<{ run_id: string; count: number; proposals: import('../types').EnrichedProposal[] }>(
      `/api/runs/${runId}/proposals${q}`
    )
  },

  getProposalDetail: (runId: string, proposalId: string, outputDir?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<import('../types').ProposalDetail>(
      `/api/runs/${runId}/proposals/${proposalId}${q}`
    )
  },

  getReviewTable: (runId: string, outputDir?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<import('../types').ReviewTableData>(`/api/runs/${runId}/review-table${q}`)
  },

  recordDecision: (
    runId: string,
    proposalId: string,
    body: {
      decision: string
      resolution_reason?: string
      edited_value?: string
      reviewer_note?: string
    },
    outputDir?: string
  ) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<import('../types').DecisionRecord>(
      `/api/runs/${runId}/proposals/${proposalId}/decision${q}`,
      { method: 'POST', body: JSON.stringify(body) }
    )
  },

  bulkAccept: (runId: string, proposalIds: string[], outputDir?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<{ run_id: string; accepted_count: number; decisions: import('../types').DecisionRecord[] }>(
      `/api/runs/${runId}/proposals/bulk-accept${q}`,
      { method: 'POST', body: JSON.stringify({ proposal_ids: proposalIds }) }
    )
  },

  bulkDecision: (
    runId: string,
    proposalIds: string[],
    decision: 'accepted' | 'rejected' | 'confirmed_no_data',
    replaceExisting: boolean,
    outputDir?: string
  ) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<{
      run_id: string
      decision: string
      recorded_count: number
      skipped_count: number
      skipped_proposal_ids: string[]
      decisions: import('../types').DecisionRecord[]
    }>(
      `/api/runs/${runId}/proposals/bulk-decision${q}`,
      { method: 'POST', body: JSON.stringify({ proposal_ids: proposalIds, decision, replace_existing: replaceExisting }) }
    )
  },

  getProgress: (runId: string, outputDir?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<import('../types').ReviewProgress>(`/api/runs/${runId}/progress${q}`)
  },

  getReviewProgress: (runId: string, outputDir?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<import('../types').ReviewProgress>(`/api/runs/${runId}/progress-review${q}`)
  },

  getReviewerSummary: (runId: string, outputDir?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<import('../types').ReviewerSummary>(`/api/runs/${runId}/reviewer-summary${q}`)
  },

  getMatchingSummary: (runId: string, outputDir?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<import('../types').MatchingSummary>(`/api/runs/${runId}/matching/summary${q}`)
  },

  getUnmatched: (runId: string, outputDir?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<{ run_id: string; unmatched: unknown[] }>(`/api/runs/${runId}/matching/unmatched${q}`)
  },

  getAmbiguous: (runId: string, outputDir?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<{ run_id: string; ambiguous: unknown[] }>(`/api/runs/${runId}/matching/ambiguous${q}`)
  },

  getConflicts: (runId: string, outputDir?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<{ run_id: string; conflicts: unknown[] }>(`/api/runs/${runId}/matching/conflicts${q}`)
  },

  abortRun: (runId: string, outputDir?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<{ run_id: string; status: string }>(`/api/runs/${runId}/abort${q}`, {
      method: 'POST',
    })
  },

  triggerExport: (runId: string, outputDir?: string, _replaceHash?: string, previewRevision?: string) => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return request<import('../types').ExportResult>(`/api/runs/${runId}/export${q}`, {
      headers: previewRevision ? { 'If-Match': previewRevision } : undefined,
      method: 'POST',
    })
  },

  // Assets — return URL strings (no fetch needed)
  getPdfUrl: (runId: string, pdfId: string, outputDir?: string): string => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return capabilityUrl(`${API_BASE}/api/runs/${runId}/assets/pdf/${pdfId}${q}`)
  },

  getFigureUrl: (runId: string, pdfId: string, figureId: string, outputDir?: string): string => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return capabilityUrl(`${API_BASE}/api/runs/${runId}/assets/figures/${pdfId}/${figureId}${q}`)
  },

  getPageImageUrl: (runId: string, pdfId: string, pageNumber: number, outputDir?: string): string => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return capabilityUrl(`${API_BASE}/api/runs/${runId}/assets/pages/${pdfId}/${pageNumber}${q}`)
  },

  openPdfInLocalViewer: async (runId: string, pdfId: string, outputDir?: string) => {
    const q=outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    const path=`/api/runs/${runId}/assets/pdf/${pdfId}/open`
    const approval=await request<{approval_token:string;path:string}>(`${path}/prepare${q}`,{method:'POST'})
    if (!window.confirm(`Open this approved PDF in your system viewer?\n${approval.path}`)) throw new Error('Opening cancelled')
    return request<{ok: boolean; path: string}>(`${path}${q}`,{method:'POST',body:JSON.stringify({approval_token:approval.approval_token})})
  },

  getWorkbookDownloadUrl: (runId: string, outputDir?: string): string => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return capabilityUrl(`${API_BASE}/api/runs/${runId}/downloads/workbook${q}`)
  },

  getAuditLogDownloadUrl: (runId: string, outputDir?: string): string => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return capabilityUrl(`${API_BASE}/api/runs/${runId}/downloads/audit-log${q}`)
  },

  getRunSummaryDownloadUrl: (runId: string, outputDir?: string): string => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return capabilityUrl(`${API_BASE}/api/runs/${runId}/downloads/run-summary${q}`)
  },

  getReviewerSummaryDownloadUrl: (runId: string, outputDir?: string): string => {
    const q = outputDir ? `?output_dir=${encodeURIComponent(outputDir)}` : ''
    return capabilityUrl(`${API_BASE}/api/runs/${runId}/downloads/reviewer-summary${q}`)
  },

  createRunEventsSource: (outputDir?: string, runId?: string): SessionEventSource => {
    const search = new URLSearchParams()
    if (outputDir) search.set('output_dir', outputDir)
    if (runId) search.set('run_id', runId)
    const suffix = search.size > 0 ? `?${search.toString()}` : ''
    return new SessionEventSource(`${API_BASE}/api/runs/events${suffix}`)
  },
}

// Downloads use authorization headers; tokens never appear in hyperlink URLs.
document.addEventListener('click', event => {
  const link = (event.target as Element)?.closest?.('a')
  if (!link || !link.href.startsWith(`${API_BASE}/api/`)) return
  event.preventDefault()
  void downloadAuthenticated(link.href).catch(error => window.alert(String(error)))
})

const lastActions = new Map<string, string>()
function captureAction(runId: string, result: unknown) {
  const value = result as { action_id?: string; decisions?: { action_id?: string }[] }
  const action = value.action_id || value.decisions?.[0]?.action_id
  if (action) lastActions.set(runId, action)
}
const originalrecordDecision = api.recordDecision
api.recordDecision = (...args: Parameters<typeof originalrecordDecision>) => guardReview(async () => {
  const result = await originalrecordDecision(...args)
  captureAction(args[0], result)
  return result
})
const originalbulkAccept = api.bulkAccept
api.bulkAccept = (...args: Parameters<typeof originalbulkAccept>) => guardReview(async () => {
  const result = await originalbulkAccept(...args)
  captureAction(args[0], result)
  return result
})
const originalbulkDecision = api.bulkDecision
api.bulkDecision = (...args: Parameters<typeof originalbulkDecision>) => guardReview(async () => {
  const result = await originalbulkDecision(...args)
  captureAction(args[0], result)
  return result
})

export async function undoLastAction(runId: string, outputDir: string) {
  const action = lastActions.get(runId)
  if (!action) throw new Error('No action from this browser session is available to undo.')
  await guardReview(() => request(`/api/runs/${runId}/proposals/undo${qs({ output_dir: outputDir })}`, { method: 'POST', body: JSON.stringify({ action_id: action }) }))
  lastActions.delete(runId)
}

export async function loadExportPreview(runId: string, outputDir: string) {
  const response = await sessionFetch(`${API_BASE}/api/runs/${runId}/export-preview${qs({ output_dir: outputDir })}`)
  if (!response.ok) throw new Error('Could not prepare export preview')
  return { ...await response.json(), revision: response.headers.get('X-Decision-Revision') } as ExportPreviewData
}

export interface ExportPreviewData {
  changes: { row_id: string; column_name: string; before: unknown; after: unknown }[]
  counts: Record<string, number>
  preserved_values: number
  destination: string
  warnings: string[]
  fidelity: string
  revision: string
}
