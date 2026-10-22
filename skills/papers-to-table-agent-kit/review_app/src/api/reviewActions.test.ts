import { afterEach, expect, test, vi } from 'vitest'
afterEach(() => { localStorage.clear(); vi.resetModules() })
test('offline undo restores the package baseline edit and invalidates an older preview', async () => {
  window.__REVIEW_MODE__ = 'offline'
  window.__REVIEW_PACKAGE__ = {
    schema_version: 'papers_to_table.review_package.v1', run_id: 'run', run_content_digest: 'a'.repeat(64),
    columns: [{ column_name: 'Species', field_type: 'text' }],
    rows: [{ row_id: 'row', values: { Species: '' } }],
    proposals: [{ proposal_id: 'p', run_id: 'run', cell_id: 'c', row_id: 'row', pdf_id: 'pdf', column_name: 'Species', proposed_value: 'mouse',
      latest_decision: { decision: 'accepted_with_edit', edited_value: 'human', proposal_id: 'p', run_content_digest: 'a'.repeat(64) } }],
  } as typeof window.__REVIEW_PACKAGE__
  const { api, undoLastAction, loadExportPreview } = await import('./client')
  const before = await loadExportPreview('run', '')
  await api.recordDecision('run', 'p', { decision: 'rejected' })
  await expect(api.downloadDecisions(before.revision)).rejects.toThrow('Review changed')
  await undoLastAction('run', '')
  const detail = await api.getProposalDetail('run', 'p')
  expect(detail.latest_decision?.decision).toBe('accepted_with_edit')
  expect(detail.latest_decision?.edited_value).toBe('human')
  expect(detail.decision_history).toHaveLength(2)
})
