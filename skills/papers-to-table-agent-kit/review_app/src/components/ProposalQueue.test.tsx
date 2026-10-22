import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ProposalQueue } from './ProposalQueue'
import type { EnrichedProposal } from '../types'

const mockListProposals = vi.fn()
vi.mock('../api/client', () => ({
  api: {
    listProposals: (...args: Parameters<typeof mockListProposals>) => mockListProposals(...args),
  },
}))

function makeProposal(proposalId: string, columnName: string): EnrichedProposal {
  return {
    proposal_id: proposalId,
    run_id: 'standalone_run',
    cell_id: `${proposalId}_cell`,
    row_id: `${proposalId}_row`,
    column_name: columnName,
    pdf_id: `${proposalId}_paper`,
    proposal_status: 'value_proposed',
    evidence_status: 'direct_strong',
    review_bucket: 'review',
    reason_codes: [],
    proposed_value: `${columnName} value`,
    rationale: null,
    calculation: null,
    primary_evidence_id: null,
    ordered_supporting_evidence_ids: [],
    evidence_ids: [],
    needs_more_evidence: false,
    is_verify_mode: false,
    created_at: '2026-01-01T00:00:00Z',
    latest_decision: null,
    is_figure_derived: false,
    is_fallback_evidence: false,
    paper_title: proposalId,
    paper_authors: 'Smith, J.',
    paper_year: '2026',
  }
}

describe('standalone ProposalQueue', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  it('preserves group order and collapsed state across a decision refresh', async () => {
    const first = makeProposal('p-first', 'first_column')
    const second = makeProposal('p-second', 'second_column')
    const reviewedFirst: EnrichedProposal = {
      ...first,
      latest_decision: {
        review_decision_id: 'd-first',
        run_id: 'standalone_run',
        proposal_id: first.proposal_id,
        cell_id: first.cell_id,
        decision: 'accepted',
        resolution_reason: null,
        edited_value: null,
        reviewer_note: null,
        decided_at: '2026-01-01T01:00:00Z',
      },
    }
    mockListProposals
      .mockResolvedValueOnce({ proposals: [first, second], run_id: 'standalone_run', count: 2 })
      .mockResolvedValue({ proposals: [reviewedFirst, second], run_id: 'standalone_run', count: 2 })

    const props = {
      runId: 'standalone_run',
      outputDir: '',
      selectedProposalId: 'p-first',
      selectedProposalIds: ['p-first'],
      onSelect: vi.fn(),
      onSelectionChange: vi.fn(),
      mode: 'column' as const,
      filter: 'all' as const,
      onModeChange: vi.fn(),
      onFilterChange: vi.fn(),
    }
    const { rerender } = render(<ProposalQueue {...props} refreshVersion={0} />)

    fireEvent.click((await screen.findByText('first_column')).closest('button')!)
    expect(document.querySelector('[data-proposal-id="p-first"]')).toBeNull()

    rerender(<ProposalQueue {...props} refreshVersion={1} />)

    await screen.findByText(/0 pending · 1 item/i)
    const firstGroup = screen.getByText('first_column')
    const secondGroup = screen.getByText('second_column')
    expect(firstGroup.compareDocumentPosition(secondGroup) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(document.querySelector('[data-proposal-id="p-first"]')).toBeNull()
  })
})
