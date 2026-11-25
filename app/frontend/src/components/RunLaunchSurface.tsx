import { useEffect, useId, useMemo, useRef, useState } from 'react'
import { api } from '../api/client'
import type { CreateRunRequest, RunData, RunPreflight } from '../types'

interface Props {
  onRunCreated: (run: RunData) => void
}

function PathField({
  label,
  value,
  placeholder,
  buttonLabel,
  accept,
  multiple,
  onText,
  onPick,
  stagedHandle,
}: {
  label: string
  value: string
  placeholder: string
  buttonLabel: string
  accept?: string
  multiple?: boolean
  onText: (value: string) => void
  onPick: (files: FileList | null) => void
  stagedHandle?: string | null
}) {
  const inputId = useId()
  const fileRef = useRef<HTMLInputElement>(null)
  return (
    <div>
      <label htmlFor={inputId} className="mb-1 block text-xs font-semibold uppercase tracking-[0.12em] text-slate-500">{label}</label>
      <div className="flex gap-2">
        <input
          id={inputId}
          type="text"
          value={value}
          onChange={(event) => onText(event.target.value)}
          placeholder={placeholder}
          className="min-w-0 flex-1 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-hidden transition focus:border-slate-400 focus:ring-2 focus:ring-slate-100"
        />
        <input
          ref={fileRef}
          type="file"
          accept={accept}
          multiple={multiple}
          className="hidden"
          onChange={(event) => onPick(event.target.files)}
        />
        <button
          type="button"
          onClick={() => fileRef.current?.click()}
          className="shrink-0 rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
        >
          {buttonLabel}
        </button>
      </div>
      {stagedHandle && <div><p role="status" className="mt-1 text-xs text-emerald-700">Ready — {value}</p><details className="text-xs text-slate-500"><summary>Details</summary>{stagedHandle}</details></div>}
    </div>
  )
}

export function RunLaunchSurface({ onRunCreated }: Props) {
  const [configPath, setConfigPath] = useState('config.json')
  const [tablePath, setTablePath] = useState('')
  const [schemaPath, setSchemaPath] = useState('')
  const [pdfDir, setPdfDir] = useState('')
  const [outputDir, setOutputDir] = useState('./runs')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [tableStagedHandle, setTableStagedHandle] = useState<string | null>(null)
  const [schemaStagedHandle, setSchemaStagedHandle] = useState<string | null>(null)
  const [pdfDirStagedHandle, setPdfDirStagedHandle] = useState<string | null>(null)
  const [stagingStatus, setStagingStatus] = useState<string | null>(null)

  const [preflight, setPreflight] = useState<RunPreflight | null>(null)
  const [checkedRequest, setCheckedRequest] = useState('')
  const [checking, setChecking] = useState(false)
  const [uploads, setUploads] = useState(0)
  const uploadVersions = useRef<Record<string, number>>({})
  const checkVersion = useRef(0)
  const request = useMemo<CreateRunRequest>(() => {
    const payload: CreateRunRequest = {
      config_path: configPath.trim() || 'config.json',
      output_dir: outputDir.trim() || './runs',
    }
    if (tableStagedHandle) payload.table_staged_handle = tableStagedHandle
    else if (tablePath.trim()) payload.table_path = tablePath.trim()
    if (schemaStagedHandle) payload.schema_staged_handle = schemaStagedHandle
    else if (schemaPath.trim()) payload.schema_path = schemaPath.trim()
    if (pdfDirStagedHandle) payload.pdf_dir_staged_handle = pdfDirStagedHandle
    else if (pdfDir.trim()) payload.pdf_dir = pdfDir.trim()
    return payload
  }, [configPath, outputDir, pdfDir, pdfDirStagedHandle, schemaPath, schemaStagedHandle, tablePath, tableStagedHandle])

  const requestKey = JSON.stringify(request)
  useEffect(() => { checkVersion.current++; setPreflight(null); setCheckedRequest('') }, [requestKey])
  const ready = preflight?.readiness.ok && checkedRequest === requestKey && uploads === 0
  async function checkInputs() {
    const version = ++checkVersion.current
    setChecking(true); setError(null)
    try {
      const result = await api.preflightRun(request)
      if (version !== checkVersion.current) return
      setPreflight(result); setCheckedRequest(requestKey)
    } catch (err) { if (version === checkVersion.current) setError(String(err)) }
    finally { setChecking(false) }
  }
  function downloadStarter(kind: 'table' | 'schema') {
    const content = kind === 'table'
      ? 'Title,Authors,Publication Year,Species\nExample paper,Example author,2026,\n'
      : "column_name,description,field_type,answer_mode\nSpecies,Species used in the reported experiments.,text,concise\nMain author claim,Concise 1-3 sentence synthesis of the authors' primary conclusion and scope.,text,synthesis\n"
    const url = URL.createObjectURL(new Blob([content], { type: 'text/csv;charset=utf-8' }))
    const link = document.createElement('a'); link.href = url; link.download = `${kind}_starter.csv`; link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }

  async function stageFiles(kind: 'table_path' | 'schema_path' | 'pdf_dir', selected: FileList | null) {
    if (!selected || selected.length === 0) return
    const version = (uploadVersions.current[kind] || 0) + 1
    uploadVersions.current[kind] = version
    setUploads(n => n + 1); setPreflight(null); checkVersion.current++
    const files = Array.from(selected)
    setError(null)
    setStagingStatus(`Staging ${kind.replace('_path', '')} input...`)
    try {
      const response = await api.stageInputFiles(kind, files, outputDir.trim() || './runs')
      if (uploadVersions.current[kind] !== version) return
      if (kind === 'table_path') {
        setTableStagedHandle(response.handle)
        setTablePath(response.logical_source)
      } else if (kind === 'schema_path') {
        setSchemaStagedHandle(response.handle)
        setSchemaPath(response.logical_source)
      } else {
        setPdfDirStagedHandle(response.handle)
        setPdfDir(response.logical_source)
      }
      setStagingStatus(`Ready: ${response.logical_source}`)
    } catch (err) {
      if (uploadVersions.current[kind] === version) { setError(err instanceof Error ? err.message : String(err)); setStagingStatus(null) }
    } finally { setUploads(n => n - 1) }
  }

  async function handleCreateRun() {
    if (!ready || loading) return
    setLoading(true)
    setError(null)
    try {
      const resp = await api.createRun(request)
      const runData = await api.getRun(resp.run_id, outputDir.trim() || './runs')
      onRunCreated(runData)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="space-y-4" data-testid="run-launch-surface">
      <PathField
        label="Table"
        value={tablePath}
        placeholder="Select a table file or enter a path on this computer"
        buttonLabel="Browse..."
        accept=".xlsx,.csv"
        onText={(value) => {
          uploadVersions.current['table_path'] = (uploadVersions.current['table_path'] || 0) + 1
          setTablePath(value)
          setTableStagedHandle(null)
        }}
        onPick={(files) => void stageFiles('table_path', files)}
        stagedHandle={tableStagedHandle}
      />

      <PathField
        label="Schema"
        value={schemaPath}
        placeholder="Select a schema CSV or enter a path on this computer"
        buttonLabel="Browse..."
        accept=".csv"
        onText={(value) => {
          uploadVersions.current['schema_path'] = (uploadVersions.current['schema_path'] || 0) + 1
          setSchemaPath(value)
          setSchemaStagedHandle(null)
        }}
        onPick={(files) => void stageFiles('schema_path', files)}
        stagedHandle={schemaStagedHandle}
      />

      <PathField
        label="PDFs"
        value={pdfDir}
        placeholder="Select PDFs or enter a PDF folder on this computer"
        buttonLabel="Browse..."
        accept=".pdf,application/pdf"
        multiple
        onText={(value) => {
          uploadVersions.current['pdf_dir'] = (uploadVersions.current['pdf_dir'] || 0) + 1
          setPdfDir(value)
          setPdfDirStagedHandle(null)
        }}
        onPick={(files) => void stageFiles('pdf_dir', files)}
        stagedHandle={pdfDirStagedHandle}
      />

      <div className="grid gap-3 sm:grid-cols-2">
        <div>
          <label htmlFor="launch-output" className="mb-1 block text-xs font-semibold uppercase tracking-[0.12em] text-slate-500">Output directory</label>
          <input
            type="text"
            id="launch-output"
            value={outputDir}
            onChange={(event) => {
              for (const key of Object.keys(uploadVersions.current)) uploadVersions.current[key]++
              setTableStagedHandle(null); setSchemaStagedHandle(null); setPdfDirStagedHandle(null)
              setOutputDir(event.target.value)
            }}
            placeholder="./runs"
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-hidden transition focus:border-slate-400 focus:ring-2 focus:ring-slate-100"
          />
        </div>
        <div>
          <label htmlFor="launch-config" className="mb-1 block text-xs font-semibold uppercase tracking-[0.12em] text-slate-500">Config file</label>
          <input
            type="text"
            id="launch-config"
            value={configPath}
            onChange={(event) => {
              setConfigPath(event.target.value)
            }}
            placeholder="config.json"
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-2 text-sm outline-hidden transition focus:border-slate-400 focus:ring-2 focus:ring-slate-100"
          />
        </div>
      </div>

      {stagingStatus && (
        <div role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 px-3 py-2 text-xs text-emerald-700">{stagingStatus}</div>
      )}

      {error && (
        <div className="rounded-xl border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700">
          <strong role="alert">Error:</strong> {error}
        </div>
      )}

      <div className="flex gap-3 text-sm">
        <button onClick={() => downloadStarter('table')}>Download starter table</button>
        <button onClick={() => downloadStarter('schema')}>Download starter schema</button>
      </div>
      <button onClick={checkInputs} disabled={checking || loading || uploads > 0} className="rounded-lg border px-4 py-2 disabled:opacity-50">{checking ? 'Checking…' : 'Check inputs'}</button>
      {preflight && <section aria-live="polite" className="space-y-2 rounded-lg border p-3 text-sm">
        <p>{preflight.scope.pdf_count} PDFs · {preflight.scope.table_rows} table rows · {preflight.scope.schema_columns} fields</p>
        <p>Table scope: {preflight.scope.blank_target_cells} blank target cells · {preflight.scope.populated_target_cells} populated target cells</p>
        <p>PDF matching: Not checked until parsing. Extraction scope may differ from table scope.</p>
        <p>Mode: {preflight.run_mode} · Model: {preflight.provider.text_model_id} · {preflight.provider.locality}</p>
        <p>{preflight.readiness.ok ? 'Ready to start' : 'Resolve these issues before starting'}</p>
        {[...preflight.readiness.errors, ...preflight.readiness.warnings].map((message, i) => <p key={i}>{message}</p>)}
        {preflight.preview && <details><summary>Preview table and schema</summary>
          <div className="max-h-64 overflow-auto"><table><thead><tr>{preflight.preview.columns.map(c => <th key={c}>{c}</th>)}</tr></thead><tbody>
          {preflight.preview.rows.map((row, i) => <tr key={i}>{preflight.preview!.columns.map(c => <td key={c}>{String(row[c] ?? '')}</td>)}</tr>)}
          </tbody></table></div>
          {preflight.preview.fields.map((field, i) => <p key={i}><strong>{String(field.column_name)}</strong>: {String(field.description)} ({String(field.field_type || 'text')}) {JSON.stringify(field.allowed_values || '')}</p>)}
        </details>}
      </section>}
      <div className="flex">
        <button
          type="button"
          onClick={handleCreateRun}
          disabled={loading || checking || !ready}
          className="inline-flex w-full items-center justify-center rounded-lg bg-slate-950 px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {loading ? 'Starting...' : 'Start run'}
        </button>
      </div>
    </div>
  )
}
