import { render, screen, fireEvent, waitFor } from '@testing-library/react'
import { vi, describe, it, expect, beforeEach } from 'vitest'
import { ReviewActionArea } from './ReviewActionArea'
import type { EnrichedProposal } from '../types'

// vi.mock factory cannot reference outer variables (hoisted)
const mockRecordDecision = vi.fn()
const mockBulkAccept = vi.fn()
const mockGetProposalDetail = vi.fn()
vi.mock('../api/client', () => ({
  api: {
    recordDecision: (...args: Parameters<typeof mockRecordDecision>) => mockRecordDecision(...args),
    bulkAccept: (...args: Parameters<typeof mockBulkAccept>) => mockBulkAccept(...args),
    getProposalDetail: (...args: Parameters<typeof mockGetProposalDetail>) => mockGetProposalDetail(...args),
  },
}))

function makeProposal(overrides: Partial<EnrichedProposal> = {}): EnrichedProposal {
  return {
    proposal_id: 'p1',
    run_id: 'r1',
    cell_id: 'c1',
    row_id: 'row-001',
    column_name: 'sample_size',
    pdf_id: 'paper-a',
    proposal_status: 'value_proposed',
    evidence_status: 'direct_strong',
    review_bucket: 'review',
    reason_codes: [],
    proposed_value: '120',
    rationale: null,
    calculation: null,
    primary_evidence_id: null,
    ordered_supporting_evidence_ids: [],
    evidence_ids: [],
    warning_flags: [],
    needs_more_evidence: false,
    is_verify_mode: false,
    existing_value: null,
    provider_mode: 'text',
    created_at: '2024-01-01T00:00:00Z',
    latest_decision: null,
    warning_categories: [],
    is_figure_derived: false,
    is_fallback_evidence: false,
    paper_title: 'A sample MPRA paper',
    paper_authors: 'Smith, J.',
    paper_year: '2024',
    ...overrides,
  }
}

const mockProposal = makeProposal()

describe('ReviewActionArea', () => {
  const onDecisionRecorded = vi.fn()
  const onNext = vi.fn()
  const onPrev = vi.fn()

  beforeEach(() => {
    onDecisionRecorded.mockClear()
    onNext.mockClear()
    onPrev.mockClear()
    mockRecordDecision.mockClear()
    mockBulkAccept.mockClear()
    mockGetProposalDetail.mockReset()
    mockRecordDecision.mockResolvedValue({ review_decision_id: 'd1' })
    mockBulkAccept.mockResolvedValue({ accepted_count: 2, decisions: [] })
  })

  it('centers the decision controls', () => {
    render(
      <ReviewActionArea
        proposal={mockProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[mockProposal, makeProposal({ proposal_id: 'p2' })]}
        focusEditSignal={0}
      />
    )

    expect(screen.getByTestId('decision-controls')).toHaveClass('justify-center')
    expect(screen.getByText(/Bulk accept 2 pending/i).parentElement).toHaveClass('justify-center')
  })

  it('accept button calls recordDecision with accepted', async () => {
    render(
      <ReviewActionArea
        proposal={mockProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[mockProposal, makeProposal({ proposal_id: 'p2' })]}
        focusEditSignal={0}
      />
    )
    const acceptBtn = screen.getByText('Accept')
    fireEvent.click(acceptBtn)
    await waitFor(() => {
      expect(mockRecordDecision).toHaveBeenCalledWith('r1', 'p1', { decision: 'accepted' }, './runs')
    })
    expect(onDecisionRecorded).toHaveBeenCalledWith({ autoAdvance: true })
  })

  it('reject button calls recordDecision with rejected', async () => {
    render(
      <ReviewActionArea
        proposal={mockProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[mockProposal]}
        focusEditSignal={0}
      />
    )
    fireEvent.click(screen.getByText('Reject'))
    await waitFor(() => {
      expect(mockRecordDecision).toHaveBeenCalledWith('r1', 'p1', { decision: 'rejected' }, './runs')
    })
  })

  it('bulk accept shows confirmation dialog with pending count only', () => {
    // p2 is pending, p3 has a decision — bulk count should be 1 (only p2)
    const decidedProposal = makeProposal({
      proposal_id: 'p3',
      latest_decision: {
        review_decision_id: 'd3',
        run_id: 'r1',
        proposal_id: 'p3',
        cell_id: 'c3',
        decision: 'accepted',
        resolution_reason: null,
        edited_value: null,
        reviewer_note: null,
        decided_at: '2024-01-01T00:00:00Z',
      },
    })
    render(
      <ReviewActionArea
        proposal={mockProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[mockProposal, makeProposal({ proposal_id: 'p2' }), decidedProposal]}
        focusEditSignal={0}
      />
    )
    const bulkBtn = screen.getByText(/Bulk accept 2 pending/i)
    fireEvent.click(bulkBtn)
    expect(screen.getByText(/Confirm bulk accept/i)).toBeInTheDocument()
    expect(screen.getByText(/recorded as bulk acceptance/i)).toBeInTheDocument()
  })

  it('accept-with-edit shows text input when clicked', () => {
    render(
      <ReviewActionArea
        proposal={mockProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[mockProposal]}
        focusEditSignal={0}
      />
    )
    fireEvent.click(screen.getByText('Edit'))
    expect(screen.getByPlaceholderText(/Enter corrected value/i)).toBeInTheDocument()
  })

  it('accept-with-edit submits edited value on Save', async () => {
    render(
      <ReviewActionArea
        proposal={mockProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[mockProposal]}
        focusEditSignal={0}
      />
    )
    fireEvent.click(screen.getByText('Edit'))
    const input = screen.getByPlaceholderText(/Enter corrected value/i)
    fireEvent.change(input, { target: { value: '150' } })
    fireEvent.click(screen.getByText('Save'))
    await waitFor(() => {
      expect(mockRecordDecision).toHaveBeenCalledWith(
        'r1',
        'p1',
        { decision: 'accepted_with_edit', edited_value: '150' },
        './runs'
      )
    })
  })

  it('next button calls onNext', () => {
    render(
      <ReviewActionArea
        proposal={mockProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[mockProposal]}
        focusEditSignal={0}
      />
    )
    fireEvent.click(screen.getByRole('button', { name: /Next proposal/i }))
    expect(onNext).toHaveBeenCalled()
  })

  it('focusEditSignal opens and focuses edit input', async () => {
    const { rerender } = render(
      <ReviewActionArea
        proposal={mockProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[mockProposal]}
        focusEditSignal={0}
      />
    )

    rerender(
      <ReviewActionArea
        proposal={mockProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[mockProposal]}
        focusEditSignal={1}
      />
    )

    await waitFor(() => {
      expect(screen.getByPlaceholderText(/Enter corrected value/i)).toHaveFocus()
    })
  })

  it('uses a 5-row textarea for synthesis and narrative answer_mode fields', async () => {
    mockGetProposalDetail.mockResolvedValueOnce({
      column_definition: { field_type: 'text', answer_mode: 'synthesis' },
    })
    render(
      <ReviewActionArea
        proposal={mockProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[mockProposal]}
        focusEditSignal={0}
      />
    )
    fireEvent.click(screen.getByText('Edit'))
    await waitFor(() => {
      expect(screen.getByLabelText('Corrected value')).toHaveAttribute('rows', '5')
    })
  })

  it('uses a 5-row textarea when edit value exceeds 100 characters and 3 rows for short concise text', async () => {
    const longProposal = makeProposal({
      proposal_id: 'p-long',
      proposed_value: 'B'.repeat(120),
    })
    const { unmount } = render(
      <ReviewActionArea
        proposal={longProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[longProposal]}
        focusEditSignal={0}
      />
    )
    fireEvent.click(screen.getByText('Edit'))
    expect(screen.getByLabelText('Corrected value')).toHaveAttribute('rows', '5')
    unmount()

    mockGetProposalDetail.mockResolvedValueOnce({
      column_definition: { field_type: 'text', answer_mode: 'concise' },
    })
    render(
      <ReviewActionArea
        proposal={mockProposal}
        runId="r1"
        outputDir="./runs"
        onDecisionRecorded={onDecisionRecorded}
        onNext={onNext}
        onPrev={onPrev}
        visibleProposals={[mockProposal]}
        focusEditSignal={0}
      />
    )
    fireEvent.click(screen.getByText('Edit'))
    await waitFor(() => {
      expect(screen.getByLabelText('Corrected value')).toHaveAttribute('rows', '3')
    })
  })
})


it('keeps an unsaved multiline draft with its proposal across navigation', () => {
  const a = makeProposal({ proposal_id: 'draft-a', proposed_value: 'original a' })
  const b = makeProposal({ proposal_id: 'draft-b', proposed_value: 'original b' })
  const props = { runId: 'draft-run', outputDir: './runs', onDecisionRecorded: vi.fn(), onNext: vi.fn(), onPrev: vi.fn(), visibleProposals: [a, b] }
  const { rerender } = render(<ReviewActionArea key={a.proposal_id} {...props} proposal={a} />)
  fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
  expect(screen.getByLabelText('Corrected value')).toHaveValue('original a')
  fireEvent.change(screen.getByLabelText('Corrected value'), { target: { value: 'draft\nsecond line' } })
  rerender(<ReviewActionArea key={b.proposal_id} {...props} proposal={b} />)
  fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
  expect(screen.getByLabelText('Corrected value')).toHaveValue('original b')
  rerender(<ReviewActionArea key={a.proposal_id} {...props} proposal={a} />)
  fireEvent.click(screen.getByRole('button', { name: 'Edit' }))
  expect(screen.getByLabelText('Corrected value')).toHaveValue('draft\nsecond line')
})
