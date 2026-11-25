import { draftValues } from '../api/reviewGuard'
import { useEffect, useRef, useState } from 'react'
import { api } from '../api/client'
import type { EnrichedProposal } from '../types'

interface Props {
  proposal: EnrichedProposal
  runId: string
  outputDir: string
  onDecisionRecorded: (options?: { autoAdvance?: boolean }) => void
  onNext: () => void
  onPrev: () => void
  visibleProposals: EnrichedProposal[]
  focusEditSignal?: number
}

export function ReviewActionArea({
  proposal,
  runId,
  outputDir,
  onDecisionRecorded,
  onNext,
  onPrev,
  visibleProposals,
  focusEditSignal = 0,
}: Props) {
  const draftKey = `${outputDir}:${runId}:${proposal.proposal_id}`
  const [editValue, setEditValue] = useState(() => draftValues.get(draftKey) ?? proposal.latest_decision?.edited_value ?? proposal.proposed_value ?? '')
  const [field, setField] = useState<Record<string, unknown>>({})
  useEffect(() => { let active = true; api.getProposalDetail?.(runId, proposal.proposal_id, outputDir)?.then(d => { if (active) setField(d.column_definition || {}) }).catch(() => {}); return () => { active = false } }, [runId, proposal.proposal_id, outputDir])
  const kind = String(field.field_type || 'text')
  const answerMode = String(field.answer_mode || '').toLowerCase()
  const textareaRows = answerMode === 'synthesis' || answerMode === 'narrative' || editValue.length > 100 ? 5 : kind === 'text' ? 3 : 1
  const choices = kind === 'boolean' ? ['true', 'false'] : Array.isArray(field.allowed_values) ? field.allowed_values.map(String) : []
  const validEdit = !!editValue.trim() && (!['number', 'numeric'].includes(kind) || Number.isFinite(Number(editValue))) && (!choices.length || choices.includes(editValue))
  const [showEditInput, setShowEditInput] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [showBulkConfirm, setShowBulkConfirm] = useState(false)
  const editInputRef = useRef<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement | null>(null)

  // Only count proposals that have not yet been decided (pending)
  const pendingProposals = visibleProposals.filter(
    (p) => !p.latest_decision
  )
  const pendingCount = pendingProposals.length

  useEffect(() => {
    if (focusEditSignal === 0) return
    setShowEditInput(true)
  }, [focusEditSignal])

  useEffect(() => {
    if (!showEditInput) return
    editInputRef.current?.focus()
    if (editInputRef.current && 'select' in editInputRef.current) editInputRef.current.select()
  }, [showEditInput, focusEditSignal])

  async function decide(
    decision: string,
    extras?: { edited_value?: string; reviewer_note?: string }
  ) {
    setLoading(true)
    setError(null)
    try {
      await api.recordDecision(runId, proposal.proposal_id, { decision, ...extras }, outputDir)
      setShowEditInput(false)
      draftValues.delete(draftKey)
      onDecisionRecorded({ autoAdvance: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }

  async function handleBulkAccept() {
    setShowBulkConfirm(false)
    setLoading(true)
    setError(null)
    try {
      const ids = pendingProposals.map(p => p.proposal_id)
      await api.bulkAccept(runId, ids, outputDir)
      onDecisionRecorded()
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setLoading(false)
    }
  }

  const isDecided = !!proposal.latest_decision
  const currentDecision = proposal.latest_decision?.decision

  return (
    <div className="shrink-0 border-t border-slate-200 bg-white px-4 py-2.5" data-testid="review-action-area">
      {/* Current decision indicator */}
      {isDecided && (
        <div className="mb-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs text-slate-600">
          Decision: <strong>{currentDecision?.replace(/_/g, ' ')}</strong>
          {proposal.latest_decision?.edited_value && (
            <span> → <em>{proposal.latest_decision.edited_value}</em></span>
          )}
          <span className="ml-2 text-slate-400">
            {new Date(proposal.latest_decision!.decided_at).toLocaleTimeString()}
          </span>
        </div>
      )}

      {/* Edit input */}
      {showEditInput && (
        <div data-review-editor className="flex flex-wrap gap-2">
          {(() => {
            const common = {
              'aria-label': 'Corrected value', placeholder: 'Enter corrected value…', value: editValue,
              onChange: (event: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement>) => { setEditValue(event.target.value); draftValues.set(draftKey, event.target.value) },
              onKeyDown: (event: React.KeyboardEvent) => {
                if (event.key === 'Enter' && (event.ctrlKey || event.metaKey) && validEdit && !loading) { event.preventDefault(); void decide('accepted_with_edit', { edited_value: editValue.trim() }) }
                if (event.key === 'Escape') setShowEditInput(false)
              },
              className: 'min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2 text-sm',
              disabled: loading, 'aria-invalid': !validEdit,
            }
            return choices.length ? <select {...common} ref={element => { editInputRef.current = element }}>
              {!choices.includes(editValue) && <option value={editValue}>{editValue || 'Choose a value'} (needs correction)</option>}
              {choices.map(value => <option key={value}>{value}</option>)}
            </select> : <textarea {...common} rows={textareaRows} ref={element => { editInputRef.current = element }} />
          })()}
          {!validEdit && <p role="status" className="text-xs text-amber-800">Enter a valid {kind} value before saving.</p>}
          <button
            onClick={() => decide('accepted_with_edit', { edited_value: editValue.trim() })}
            disabled={!validEdit || loading}
            className="rounded-lg bg-slate-950 px-4 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-50"
          >
            Save
          </button>
          <button
            onClick={() => setShowEditInput(false)}
            className="rounded-lg border border-slate-200 px-4 py-2 text-sm text-slate-700 hover:bg-slate-50"
          >
            Cancel
          </button>
        </div>
      )}

      {/* Main action buttons */}
      {!showEditInput && (
        <div className="flex flex-wrap items-center justify-center gap-2" data-testid="decision-controls">
          <span className="mr-1 text-[11px] font-semibold uppercase tracking-[0.14em] text-slate-400">Decision</span>
          <button
            onClick={onPrev}
            disabled={loading}
            title="Previous proposal (A or ←)"
            aria-label="Previous proposal"
            className="rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50"
          >
            ←
          </button>
          <button
            onClick={() => decide('rejected')}
            disabled={loading}
            title="Reject (S or ↓)"
            className="rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            Reject
          </button>
          <button
            onClick={() => setShowEditInput(true)}
            disabled={loading}
            title="Edit proposed value (E)"
            className="rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            Edit
          </button>
          <button
            onClick={() => decide('confirmed_no_data')}
            disabled={loading}
            className="rounded-md border border-slate-200 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            No Data
          </button>
          <button
            onClick={() => decide('accepted')}
            disabled={loading}
            title="Accept (W or ↑)"
            className="rounded-md border border-emerald-600 bg-emerald-600 px-3.5 py-1.5 text-sm font-semibold text-white shadow-xs hover:bg-emerald-700 disabled:opacity-50"
          >
            Accept
          </button>
          <button
            onClick={onNext}
            disabled={loading}
            title="Next proposal (D or →)"
            aria-label="Next proposal"
            className="rounded-md border border-slate-200 bg-white px-2.5 py-1.5 text-sm font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50"
          >
            →
          </button>
        </div>
      )}

      {/* Bulk accept */}
      {pendingCount > 0 && !showEditInput && (
        <div className="flex items-center justify-center gap-2">
          <button
            onClick={() => setShowBulkConfirm(true)}
            disabled={loading}
            className="text-xs text-slate-500 underline hover:text-slate-700"
          >
            Bulk accept {pendingCount} pending proposal{pendingCount !== 1 ? 's' : ''}…
          </button>
        </div>
      )}

      {/* Bulk confirm dialog */}
      {showBulkConfirm && (
        <div data-review-dialog className="space-y-2 rounded-xl border border-amber-200 bg-amber-50 p-3">
          <p className="text-xs font-medium text-amber-800">
            Bulk accept {pendingCount} pending proposals?
          </p>
          <p className="text-xs text-amber-700">This accepts all pending proposals in this view. They will be recorded as bulk acceptance, not individual review.</p>
          <div className="flex gap-2">
            <button
              onClick={handleBulkAccept}
              className="rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-semibold text-white hover:bg-amber-700"
            >
              Confirm bulk accept
            </button>
            <button
              onClick={() => setShowBulkConfirm(false)}
              className="rounded-lg border border-amber-300 px-3 py-1.5 text-xs font-semibold text-amber-900 hover:bg-amber-100"
            >
              Cancel
            </button>
          </div>
        </div>
      )}

      {/* Error */}
      {error && (
        <div className="text-xs text-rose-600">
          <strong>Error:</strong> {error}
        </div>
      )}
    </div>
  )
}
