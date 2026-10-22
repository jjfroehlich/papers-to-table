import type { EnrichedProposal } from '../types'

export function findNearbyPendingProposal(
  proposals: EnrichedProposal[],
  selectedProposalIds: string[],
  anchorProposalId: string | null,
): EnrichedProposal | null {
  const selected = new Set(selectedProposalIds)
  if (proposals.length === 0) return null

  let anchorIndex = anchorProposalId
    ? proposals.findIndex((proposal) => proposal.proposal_id === anchorProposalId)
    : -1
  if (anchorIndex < 0) {
    anchorIndex = proposals.reduce(
      (lastIndex, proposal, index) => selected.has(proposal.proposal_id) ? index : lastIndex,
      -1,
    )
  }

  if (anchorIndex < 0) {
    return proposals.find((proposal) => !selected.has(proposal.proposal_id) && !proposal.latest_decision) ?? null
  }

  for (let distance = 1; distance < proposals.length; distance += 1) {
    const forward = proposals[anchorIndex + distance]
    if (forward && !selected.has(forward.proposal_id) && !forward.latest_decision) return forward

    const backward = proposals[anchorIndex - distance]
    if (backward && !selected.has(backward.proposal_id) && !backward.latest_decision) return backward
  }

  return null
}
