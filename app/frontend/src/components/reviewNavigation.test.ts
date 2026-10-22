import { describe, expect, it } from 'vitest'
import type { EnrichedProposal } from '../types'
import { findNearbyPendingProposal } from './reviewNavigation'

function proposal(id: string, reviewed = false): EnrichedProposal {
  return {
    proposal_id: id,
    latest_decision: reviewed ? { decision: 'accepted' } : null,
  } as EnrichedProposal
}

describe('findNearbyPendingProposal', () => {
  it('continues immediately after a bulk selection when possible', () => {
    const proposals = ['p1', 'p2', 'p3', 'p4', 'p5', 'p6'].map((id) => proposal(id))

    expect(findNearbyPendingProposal(proposals, ['p4', 'p5'], 'p5')?.proposal_id).toBe('p6')
  })

  it('falls back to the closest pending proposal before the selection', () => {
    const proposals = ['p1', 'p2', 'p3', 'p4'].map((id) => proposal(id))

    expect(findNearbyPendingProposal(proposals, ['p3', 'p4'], 'p4')?.proposal_id).toBe('p2')
  })

  it('skips selected and already reviewed proposals', () => {
    const proposals = [proposal('p1'), proposal('p2', true), proposal('p3'), proposal('p4')]

    expect(findNearbyPendingProposal(proposals, ['p3'], 'p3')?.proposal_id).toBe('p4')
  })
})
