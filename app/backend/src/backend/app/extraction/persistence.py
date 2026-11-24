"""Proposal and evidence serialization plus blocked/skipped proposal factories."""

from __future__ import annotations

import hashlib
import pathlib
import re
from datetime import datetime, timezone
from typing import Optional

from ..artifacts import append_jsonl, read_json, read_jsonl, write_json
from ..ids import generate_proposal_id
from ..proposal_semantics import (
    CELL_NOT_TARGETED,
    INSUFFICIENT_EVIDENCE,
    INVALID_MODEL_OUTPUT,
    PDF_UNMATCHED,
    PROVIDER_ERROR,
    RETRIEVAL_EMPTY,
    build_semantics,
)
from ..schemas import EvidenceStatus, ProposalStatus
from .adjudication import (
    _canonical_semantics_kwargs,
    _normalize_rationale,
    _proposal_value_for_persistence,
    _semantics_fields,
)
from .models import EvidenceRecord, ProposalRecord


def _safe_run_subpath(run_dir: pathlib.Path, *parts: str) -> pathlib.Path:
    from .._security import contained
    return contained(run_dir, "/".join(parts))


def _safe_evidence_filename(evidence_id: str, max_len: int = 16) -> str:
    """Return a deterministic short filename stem for persisted evidence."""
    from .._security import safe_id
    safe = safe_id(evidence_id)
    safe = safe.replace(" ", "_")
    safe = re.sub(r"_+", "_", safe).strip("._")
    if not safe:
        safe = "evidence"
    if len(safe) <= max_len:
        return safe
    digest = hashlib.sha1(evidence_id.encode("utf-8")).hexdigest()[:10]
    truncated = safe[:max_len].rstrip("._") or "evidence"
    return f"{truncated}_{digest}"




# ---------------------------------------------------------------------------
# Serialization / persistence (T056)
# ---------------------------------------------------------------------------

def persist_proposal(
    run_dir: pathlib.Path,
    proposal: ProposalRecord,
) -> pathlib.Path:
    """Persist a proposal record to proposals.jsonl plus a lookup index."""
    p_dir = _safe_run_subpath(run_dir, "proposals")
    p_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = _safe_run_subpath(run_dir, "proposals", "proposals.jsonl")
    index_path = _safe_run_subpath(run_dir, "proposals", "proposal_index.json")

    record = proposal.model_dump(mode="json")
    append_jsonl(jsonl_path, record)

    index = {}
    if index_path.exists():
        try:
            index = read_json(index_path)
        except Exception:
            index = {}
    if index:
        line_count = len(index) + 1
    else:
        with jsonl_path.open("r", encoding="utf-8") as handle:
            line_count = sum(1 for line in handle if line.strip())
    index[proposal.proposal_id] = {
        "proposal_id": proposal.proposal_id,
        "row_id": proposal.row_id,
        "column_name": proposal.column_name,
        "pdf_id": proposal.pdf_id,
        "proposal_status": proposal.proposal_status.value,
        "evidence_status": proposal.evidence_status.value,
        "review_bucket": proposal.review_bucket.value,
        "reason_codes": list(proposal.reason_codes),
        "warning_flags": proposal.warning_flags,
        "line_number": line_count,
    }
    write_json(index_path, index)
    return jsonl_path


def persist_evidence(
    run_dir: pathlib.Path,
    evidence: EvidenceRecord,
) -> pathlib.Path:
    """Persist an evidence record as JSON under evidence/."""
    e_dir = _safe_run_subpath(run_dir, "evidence")
    e_dir.mkdir(parents=True, exist_ok=True)
    path = _safe_run_subpath(run_dir, "evidence", f"{_safe_evidence_filename(evidence.evidence_id)}.json")
    record = evidence.model_dump(mode="json")
    write_json(path, record)
    append_jsonl(_safe_run_subpath(run_dir, "evidence", "evidence.jsonl"), record)
    return path


def load_proposals(run_dir: pathlib.Path) -> list[ProposalRecord]:
    """Load all proposal records from proposals.jsonl."""
    path = _safe_run_subpath(run_dir, "proposals", "proposals.jsonl")
    if not path.exists():
        return []
    deduped: dict[str, ProposalRecord] = {}
    for record in read_jsonl(path):
        try:
            proposal = ProposalRecord.model_validate(record)
            if proposal.proposal_id in deduped:
                del deduped[proposal.proposal_id]
            deduped[proposal.proposal_id] = proposal
        except Exception:
            pass
    return list(deduped.values())


def load_evidence(run_dir: pathlib.Path) -> list[EvidenceRecord]:
    """Load all evidence records from the run directory."""
    e_dir = _safe_run_subpath(run_dir, "evidence")
    if not e_dir.exists():
        return []
    results = []
    from ..artifacts import read_json
    for p in sorted(e_dir.glob("*.json")):
        try:
            data = read_json(p)
            results.append(EvidenceRecord.model_validate(data))
        except Exception:
            pass
    return results




def reason_code_for_blocked(blocked_reason: str) -> str:
    text = str(blocked_reason or "").lower()
    if "pdf" in text and ("unmatched" in text or "no pdf matched" in text):
        return PDF_UNMATCHED
    if "provider" in text:
        return PROVIDER_ERROR
    if "parser" in text or "parse" in text:
        return INVALID_MODEL_OUTPUT
    if "retrieval" in text:
        return RETRIEVAL_EMPTY
    if "target" in text or "cell" in text:
        return CELL_NOT_TARGETED
    return INSUFFICIENT_EVIDENCE


def make_blocked_proposal(
    run_id: str,
    pdf_id: str,
    row_id: str,
    cell_id: str,
    column_name: str,
    blocked_reason: str,
    run_dir: pathlib.Path,
) -> ProposalRecord:
    """Create a blocked proposal record (T058: blocked state)."""
    proposal_id = generate_proposal_id(run_id, cell_id)
    proposal = ProposalRecord(
        proposal_id=proposal_id,
        run_id=run_id,
        pdf_id=pdf_id,
        row_id=row_id,
        column_name=column_name,
        cell_id=cell_id,
        **_semantics_fields(ProposalStatus.unresolved, EvidenceStatus.no_evidence, [reason_code_for_blocked(blocked_reason)]),
        proposed_value=None,
        rationale=blocked_reason,
        evidence_ids=[],
        warning_flags=["blocked"],
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    persist_proposal(run_dir, proposal)
    return proposal


def make_skipped_proposal(
    run_id: str,
    pdf_id: str,
    row_id: str,
    cell_id: str,
    column_name: str,
    skip_reason: str,
    run_dir: pathlib.Path,
) -> ProposalRecord:
    """Create a skipped proposal record (T058: skipped state)."""
    proposal_id = generate_proposal_id(run_id, cell_id)
    proposal = ProposalRecord(
        proposal_id=proposal_id,
        run_id=run_id,
        pdf_id=pdf_id,
        row_id=row_id,
        column_name=column_name,
        cell_id=cell_id,
        **_semantics_fields(ProposalStatus.not_attempted, EvidenceStatus.not_applicable, [CELL_NOT_TARGETED]),
        proposed_value=None,
        rationale=skip_reason,
        evidence_ids=[],
        warning_flags=["skipped"],
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    persist_proposal(run_dir, proposal)
    return proposal
