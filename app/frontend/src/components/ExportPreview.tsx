import type { ExportPreviewData } from '../api/client'
export function ExportPreview({ preview, busy, error, onConfirm, onCancel }: { preview: ExportPreviewData; busy: boolean; error?: string | null; onConfirm: () => void; onCancel: () => void }) {
  return <div data-review-dialog role="dialog" aria-modal="true" aria-label="Export preview" className="absolute inset-4 z-50 flex flex-col gap-3 overflow-auto rounded-xl border bg-white p-6 shadow-xl">
    {error && <p role="alert" className="text-rose-700"><strong>Export failed:</strong> {error} Cancel and reopen the preview to refresh it.</p>}
    <h2 className="text-lg font-semibold">Export preview</h2>
    <p>{preview.changes.length} accepted changes · {preview.counts.pending ?? 0} pending · {preview.counts.rejected ?? 0} rejected · {preview.counts.confirmed_no_data ?? 0} no data</p>
    <p>{preview.preserved_values} populated baseline values preserved. Pending and rejected values will not be applied.</p>
    <p>Destination: {preview.destination}</p><p>{preview.fidelity}</p>
    {preview.warnings.map(w => <p key={w}>{w}</p>)}
    <table className="text-left text-sm"><thead><tr><th>Row</th><th>Field</th><th>Before</th><th>After</th></tr></thead><tbody>
      {preview.changes.map((c, i) => <tr key={i}><td>{c.row_id}</td><td>{c.column_name}</td><td>{String(c.before ?? '')}</td><td>{String(c.after ?? '')}</td></tr>)}
    </tbody></table>
    <div className="flex gap-3"><button disabled={busy} onClick={onConfirm} className="rounded bg-slate-950 px-4 py-2 text-white">Confirm export</button><button disabled={busy} onClick={onCancel}>Cancel</button></div>
  </div>
}
