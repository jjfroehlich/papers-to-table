"""Structured-output JSON schemas, prompt builders, and field-type helpers."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Optional

from ..artifacts import hash_json_data
from ..prompts import get_prompt_bundle, load_prompt_text, render_prompt_template
from ..retrieval import RetrievalResult
from ..schemas import AnswerMode, NumericValueForm, SchemaFieldType
from ..style_profiles import StyleProfile
from .models import CandidateAnswer, _coerce_text_value


# ---------------------------------------------------------------------------
# Structured output schemas (T054, T055)
# ---------------------------------------------------------------------------

# Text-model extraction response schema
TEXT_EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "proposed_value": {
            "type": ["string", "null"],
            "description": "The extracted value. null if not found.",
        },
        "state": {
            "type": "string",
            "enum": ["found", "inferred", "unclear"],
            "description": "Extraction outcome state.",
        },
        "rationale": {
            "type": ["string", "null"],
            "description": "Concise markdown-bullet rationale (≤3 bullets). null if not applicable.",
        },
        "calculation": {
            "type": ["string", "null"],
            "description": "Calculation or derivation if value was computed. null otherwise.",
        },
        "numeric_value_form": {
            "type": ["string", "null"],
            "enum": ["exact", "range", "approximate", None],
            "description": "Required when the target field is numeric.",
        },
        "quotes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "text": {"type": "string"},
                    "page": {"type": ["integer", "null"]},
                    "source_type": {
                        "type": "string",
                        "enum": [
                            "direct_quote",
                            "inferred_reasoning",
                            "calculation",
                        ],
                    },
                },
                "required": ["text", "source_type"],
            },
            "description": "Evidence quotes supporting the proposed value.",
        },
    },
    "required": ["proposed_value", "state", "rationale", "calculation", "numeric_value_form", "quotes"],
}

COMPACT_DEGRADED_TEXT_EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "proposed_value": {
            "type": ["string", "null"],
            "description": "The extracted value. null if not found.",
        },
        "state": {
            "type": "string",
            "enum": ["found", "inferred", "unclear"],
            "description": "Extraction outcome state.",
        },
        "numeric_value_form": {
            "type": ["string", "null"],
            "enum": ["exact", "range", "approximate", None],
            "description": "Required when the target field is numeric.",
        },
        "primary_quote": {
            "type": ["string", "null"],
            "description": "One best supporting quote. null if unclear.",
        },
        "primary_quote_page": {
            "type": ["integer", "null"],
            "description": "Page number for the supporting quote when known.",
        },
        "evidence_kind": {
            "type": "string",
            "enum": ["direct_quote", "inferred_reasoning", "calculation", "none"],
            "description": "Evidence type for the primary supporting quote.",
        },
        "rationale": {
            "type": ["string", "null"],
            "description": "Optional concise markdown-bullet rationale.",
        },
        "calculation": {
            "type": ["string", "null"],
            "description": "Optional calculation or derivation if value was computed.",
        },
    },
    "required": [
        "proposed_value",
        "state",
        "numeric_value_form",
        "primary_quote",
        "primary_quote_page",
        "evidence_kind",
    ],
}

# Vision-model extraction response schema (T055) — same structure, different context
VISION_EXTRACTION_SCHEMA = {
    "type": "object",
    "properties": {
        "proposed_value": {
            "type": ["string", "null"],
        },
        "state": {
            "type": "string",
            "enum": ["found", "inferred", "unclear"],
        },
        "rationale": {
            "type": ["string", "null"],
        },
        "numeric_value_form": {
            "type": ["string", "null"],
            "enum": ["exact", "range", "approximate", None],
        },
        "figure_description": {
            "type": ["string", "null"],
            "description": "What the figure shows that supports the value.",
        },
        "caption_relevant": {
            "type": ["boolean", "null"],
            "description": "Whether the figure caption directly supports the value.",
        },
    },
    "required": [
        "proposed_value",
        "state",
        "rationale",
        "numeric_value_form",
        "figure_description",
    ],
}

FIGURE_PLANNER_SCHEMA = {
    "type": "object",
    "properties": {
        "needs_vision": {"type": "boolean"},
        "target_figures": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "figure_ref": {"type": "string"},
                    "preferred_image": {"type": "string", "enum": ["crop", "full_page"]},
                    "reason": {"type": ["string", "null"]},
                },
                "required": ["figure_ref", "preferred_image", "reason"],
            },
        },
        "rejected_figures": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "figure_ref": {"type": "string"},
                    "reason": {"type": ["string", "null"]},
                },
                "required": ["figure_ref", "reason"],
            },
        },
        "vision_question": {"type": ["string", "null"]},
        "planner_confidence": {"type": "string", "enum": ["high", "medium", "low"]},
        "skip_reason": {"type": ["string", "null"]},
    },
    "required": [
        "needs_vision",
        "target_figures",
        "rejected_figures",
        "vision_question",
        "planner_confidence",
        "skip_reason",
    ],
}

CANDIDATE_SELECTION_SCHEMA = {
    "type": "object",
    "properties": {
        "selected_candidate_id": {"type": ["string", "null"]},
        "selected_value": {"type": ["string", "null"]},
        "selected_state": {"type": "string", "enum": ["found", "inferred", "unclear"]},
        "rejected_candidate_ids": {"type": "array", "items": {"type": "string"}},
        "rationale": {"type": ["string", "null"]},
        "needs_more_evidence": {"type": "boolean"},
    },
    "required": [
        "selected_candidate_id",
        "selected_value",
        "selected_state",
        "rejected_candidate_ids",
        "rationale",
        "needs_more_evidence",
    ],
}


def _select_text_extraction_schema(caps: Any) -> tuple[dict[str, Any], str]:
    structured_mode = getattr(caps, "structured_output_mode", None)
    if structured_mode == "json_schema":
        return TEXT_EXTRACTION_SCHEMA, "full"
    return COMPACT_DEGRADED_TEXT_EXTRACTION_SCHEMA, "compact_degraded"


def _normalize_text_extraction_result(raw_result: dict[str, Any], schema_profile: str) -> dict[str, Any]:
    normalized = dict(raw_result)
    if schema_profile == "full":
        return normalized

    if "quotes" not in normalized:
        primary_quote = _coerce_text_value(normalized.get("primary_quote"), joiner=" ")
        evidence_kind = _coerce_text_value(normalized.get("evidence_kind"), joiner="_") or "none"
        if primary_quote and evidence_kind != "none":
            normalized["quotes"] = [
                {
                    "text": primary_quote,
                    "page": normalized.get("primary_quote_page"),
                    "source_type": evidence_kind,
                }
            ]
        else:
            normalized["quotes"] = []

    normalized.setdefault("rationale", None)
    normalized.setdefault("calculation", None)
    normalized.setdefault("numeric_value_form", None)
    return normalized


# ---------------------------------------------------------------------------
# Prompt building (T053, T053a, T057a)
# ---------------------------------------------------------------------------

PROMPT_VERSION: Optional[str] = None


def get_prompt_identity(
    *,
    prompt_bundle_name: Optional[str] = None,
    prompt_bundle_path: Optional[str] = None,
) -> dict[str, object]:
    prompt_bundle = get_prompt_bundle(bundle=prompt_bundle_name, bundle_path=prompt_bundle_path)
    payload = {
        "prompt_bundle_hash": prompt_bundle["bundle_hash"],
        "prompt_manifest_hash": prompt_bundle["manifest_hash"],
        "prompt_bundle_id": prompt_bundle["bundle_id"],
        "prompt_bundle_version": prompt_bundle.get("bundle_version"),
        "prompt_keys": prompt_bundle.get("prompt_keys", []),
        "prompt_files": prompt_bundle["prompt_files"],
        "text_schema": TEXT_EXTRACTION_SCHEMA,
        "figure_schema": VISION_EXTRACTION_SCHEMA,
    }
    return {
        "prompt_version": PROMPT_VERSION,
        "prompt_hash": hash_json_data(payload),
        "prompt_bundle_id": prompt_bundle["bundle_id"],
        "prompt_bundle_version": prompt_bundle.get("bundle_version"),
        "prompt_bundle_path": prompt_bundle["bundle_path"],
        "prompt_manifest_hash": prompt_bundle["manifest_hash"],
        "prompt_bundle_hash": prompt_bundle["bundle_hash"],
        "prompt_keys_used": prompt_bundle.get("prompt_keys", []),
        "prompt_files": prompt_bundle["prompt_files"],
    }


def _build_style_guidance(profile: Optional[StyleProfile]) -> str:
    if profile is None:
        return ""
    parts = ["\nFormat guidance (shape and style only, not content):"]
    parts.append(f"- Expected length: {profile.expected_length}")
    parts.append(f"- Value shape: {profile.value_shape}")
    if profile.unit_style:
        parts.append(f"- Unit style: {profile.unit_style}")
    if profile.format_notes:
        parts.append(f"- Format notes: {profile.format_notes}")
    return "\n".join(parts)


def _build_context_block(retrieval: Optional[RetrievalResult], max_chunks: int = 14) -> str:
    if retrieval is None or not retrieval.chunks:
        return "No retrieved context available."
    # Prioritize primary retrieved chunks so early-page neighbors never evict
    # high-scoring late-page Methods/Results/Table passages.
    primary = [c for c in retrieval.chunks if not c.is_neighbor]
    neighbors = [c for c in retrieval.chunks if c.is_neighbor]
    kept = primary[:max_chunks]
    remaining = max(0, max_chunks - len(kept))
    if remaining:
        kept.extend(neighbors[:remaining])
    kept.sort(key=lambda c: (c.page_number, c.reading_order))

    parts = ["Relevant passages from the paper:"]
    for i, chunk in enumerate(kept, 1):
        tag_parts = [chunk.chunk_type.upper(), f"page {chunk.page_number}"]
        if chunk.section_context:
            tag_parts.append(f"section: {chunk.section_context}")
        if chunk.figure_ref:
            tag_parts.append(f"figure: {chunk.figure_ref}")
        if chunk.chunk_type == "table_region":
            tag_parts.append("table")
        tag = f"[{'; '.join(tag_parts)}]"
        neighbor_tag = " (context)" if chunk.is_neighbor else ""
        parts.append(f"\n--- Passage {i}{neighbor_tag} {tag} ---\n{chunk.display_text}")
    return "\n".join(parts)


def _build_field_contract(
    field_type: Optional[SchemaFieldType],
    allowed_values: Optional[list[str]],
) -> str:
    if field_type is None:
        return ""
    parts = [f"\nSchema contract:\n- field_type: {field_type.value}"]
    if field_type == SchemaFieldType.categorical and allowed_values:
        parts.append("- allowed_values: " + ", ".join(allowed_values))
    elif field_type == SchemaFieldType.number:
        parts.append("- numeric_value_form: exact, range, or approximate")
    return "\n".join(parts)


def _format_row_scope_block(row_scope_context: Optional[dict[str, str]]) -> str:
    if not row_scope_context:
        return ""
    lines = [
        f"  - {key}: {val}"
        for key, val in row_scope_context.items()
        if str(key).strip() and str(val).strip()
    ]
    if not lines:
        return ""
    return (
        "\nRow scope (extract ONLY for this specific row/target/claim; "
        "do not mix values from other experiments, cohorts, arms, or claims):\n"
        + "\n".join(lines)
    )


def build_text_extraction_prompt(
    column_name: str,
    column_description: str,
    row_context: dict,
    retrieval: Optional[RetrievalResult],
    style_profile: Optional[StyleProfile],
    field_type: Optional[SchemaFieldType] = None,
    allowed_values: Optional[list[str]] = None,
    whole_document_text: Optional[str] = None,
    is_verify_mode: bool = False,
    existing_value: Optional[str] = None,
    is_long_text: bool = False,
    answer_mode: Optional[AnswerMode | str] = None,
    rationale_mode: str = "all_proposals",
    row_scope_context: Optional[dict[str, str]] = None,
    prompt_bundle_name: Optional[str] = None,
    prompt_bundle_path: Optional[str] = None,
) -> list[dict]:
    """Build the text-model extraction prompt (T053, T053a, T057a)."""

    # Row context (paper-level metadata — kept at top as KV-cacheable shared prefix)
    row_lines = []
    for key in ("Title", "Authors", "Publication Year"):
        if key in row_context and row_context[key]:
            row_lines.append(f"  {key}: {row_context[key]}")
    row_block = "\n".join(row_lines) if row_lines else "  (no row metadata)"
    row_scope_block = _format_row_scope_block(row_scope_context)

    verify_block = ""
    if is_verify_mode and existing_value:
        verify_block = (
            f"\n\nVerify mode: The existing table value is '{existing_value}'. "
            "Compare the evidence to this existing value and report whether the paper supports, "
            "contradicts, or is ambiguous about it."
        )

    effective_mode: AnswerMode
    if isinstance(answer_mode, AnswerMode):
        effective_mode = answer_mode
    elif answer_mode is not None and str(answer_mode).strip():
        effective_mode = AnswerMode(str(answer_mode).strip().lower())
    elif is_long_text:
        effective_mode = resolve_answer_mode(column_name, column_description, field_type=field_type)
        if effective_mode == AnswerMode.concise:
            effective_mode = AnswerMode.narrative
    else:
        effective_mode = AnswerMode.concise

    # T057a: synthesis vs. unabridged narrative guidance
    long_text_note = ""
    if effective_mode == AnswerMode.synthesis:
        long_text_note = (
            "\nAnswer style (synthesis): Write 1-3 information-dense factual sentences (~20-65 words) "
            "capturing (a) the core claim, mechanism, or recommendation requested by the column description, "
            "(b) key comparative or quantitative support or trade-offs when reported, and "
            "(c) explicit scope boundaries or author hedging. Do not return a bare single-word label, "
            "and avoid filler meta-commentary such as 'The paper states that...'.\n"
            "- Author-claim attribution: Extract claims, findings, mechanisms, or recommendations made by "
            "the authors of THIS study about their own work — never report cited prior-work background "
            "statements from the Introduction (e.g., 'Previous studies showed...') as this paper's finding.\n"
            "- Recommendation and limitation honesty: If the field asks for an explicit author "
            "recommendation, implication, or limitation and the paper only reports descriptive results "
            "without making one, return proposed_value=null and state='unclear' rather than inventing advice.\n"
            "- Multi-quote grounding: Return 2-3 verbatim direct_quote items in quotes[] when distinct "
            "pillars of the synthesis come from different sentences or sections."
        )
    elif effective_mode == AnswerMode.narrative:
        long_text_note = (
            "\nThis field expects a longer narrative answer. "
            "Return the full extracted text without truncation. "
            "Do not summarize to a single sentence unless the paper only contains a sentence.\n"
            "- Multi-quote grounding: Return 2-3 verbatim direct_quote items in quotes[] when distinct "
            "pillars of the answer come from different sentences or sections."
        )

    style_block = _build_style_guidance(style_profile)
    field_contract = _build_field_contract(field_type, allowed_values)
    context_block = _build_context_block(retrieval)
    whole_document_block = ""
    if whole_document_text:
        whole_document_block = (
            "\n\nWhole-document rescue context (use only because the first pass needed more evidence):\n"
            f"{whole_document_text}"
        )

    user_content = render_prompt_template(
        "text_extraction_user",
        {
            "column_name": column_name,
            "column_description": column_description,
            "row_block": row_block,
            "row_scope_block": row_scope_block,
            "verify_block": verify_block,
            "long_text_note": long_text_note,
            "field_contract": field_contract,
            "style_block": style_block,
            "context_block": context_block,
            "whole_document_block": whole_document_block,
        },
        bundle=prompt_bundle_name,
        bundle_path=prompt_bundle_path,
    )
    if row_scope_block and "Row scope (" not in user_content:
        user_content = f"{user_content.rstrip()}\n{row_scope_block}"
    if rationale_mode == "disabled":
        user_content = (
            f"{user_content.rstrip()}\n\n"
            "Rationale policy: Return rationale=null to minimize output overhead."
        )
    elif rationale_mode == "weak_only":
        user_content = (
            f"{user_content.rstrip()}\n\n"
            "Rationale policy: Return rationale=null for straightforward state='found' answers; "
            "provide <=2 concise bullets only when state is 'inferred' or 'unclear'."
        )

    return [
        {
            "role": "system",
            "content": load_prompt_text(
                "text_extraction_system",
                bundle=prompt_bundle_name,
                bundle_path=prompt_bundle_path,
            ),
        },
        {"role": "user", "content": user_content},
    ]


def build_figure_extraction_prompt(
    column_name: str,
    column_description: str,
    caption_text: Optional[str],
    nearby_text: Optional[str],
    retrieved_context_snippets: Optional[list[str]] = None,
    figure_reference_snippets: Optional[list[str]] = None,
    section_context: Optional[str] = None,
    field_type: Optional[SchemaFieldType] = None,
    allowed_values: Optional[list[str]] = None,
    row_scope_context: Optional[dict[str, str]] = None,
    prompt_bundle_name: Optional[str] = None,
    prompt_bundle_path: Optional[str] = None,
) -> list[dict]:
    """Build the vision-model figure extraction prompt (T063)."""
    caption_block = f"Figure caption: {caption_text}" if caption_text else "No caption available."
    nearby_block = f"Nearby text: {nearby_text[:400]}" if nearby_text else ""
    retrieval_block = ""
    if retrieved_context_snippets:
        retrieval_block = "\n".join(f"- {snippet}" for snippet in retrieved_context_snippets[:4])
        retrieval_block = f"Retrieved field passages:\n{retrieval_block}"
    reference_block = ""
    if figure_reference_snippets:
        reference_block = "\n".join(f"- {snippet}" for snippet in figure_reference_snippets[:4])
        reference_block = f"Figure-reference snippets from the paper:\n{reference_block}"
    section_block = f"Likely section context: {section_context}" if section_context else ""

    user_content = render_prompt_template(
        "figure_extraction_user",
        {
            "column_name": column_name,
            "column_description": column_description,
            "field_contract": _build_field_contract(field_type, allowed_values),
            "caption_block": caption_block,
            "nearby_block": nearby_block,
            "retrieval_block": retrieval_block,
            "reference_block": reference_block,
            "section_block": section_block,
        },
        bundle=prompt_bundle_name,
        bundle_path=prompt_bundle_path,
    )
    if retrieval_block and "Retrieved field passages:" not in user_content:
        user_content = f"{user_content.rstrip()}\n\n{retrieval_block}"
    if reference_block and "Figure-reference snippets from the paper:" not in user_content:
        user_content = f"{user_content.rstrip()}\n\n{reference_block}"
    if section_block and section_block not in user_content:
        user_content = f"{user_content.rstrip()}\n\n{section_block}"
    row_scope_block = _format_row_scope_block(row_scope_context)
    if row_scope_block and "Row scope (" not in user_content:
        user_content = f"{user_content.rstrip()}\n{row_scope_block}"
    required_value_instruction = (
        "If state is 'found' or 'inferred', proposed_value must contain the extracted answer itself. "
        "Do not leave proposed_value null, blank, or filled with a placeholder when returning found/inferred."
    )
    if required_value_instruction not in user_content:
        user_content = f"{user_content.rstrip()}\n\n{required_value_instruction}"

    return [
        {
            "role": "system",
            "content": load_prompt_text(
                "figure_extraction_system",
                bundle=prompt_bundle_name,
                bundle_path=prompt_bundle_path,
            ),
        },
        {"role": "user", "content": user_content},
    ]


def build_candidate_selection_prompt(
    *,
    column_name: str,
    column_description: str,
    row_context: dict,
    candidates: list[CandidateAnswer],
    row_scope_context: Optional[dict[str, str]] = None,
) -> list[dict]:
    row_lines = []
    for key in ("Title", "Authors", "Publication Year"):
        if row_context.get(key):
            row_lines.append(f"- {key}: {row_context[key]}")
    if row_scope_context:
        for key, val in row_scope_context.items():
            if str(key).strip() and str(val).strip():
                row_lines.append(f"- [Row scope] {key}: {val}")
    candidate_payload = [candidate.model_dump(mode="json") for candidate in candidates]
    user = (
        "Select the best final answer for this table cell using only the candidate answers and their evidence IDs.\n"
        "Do not invent a new answer. If no candidate is adequately supported, select null and state unclear.\n\n"
        f"Column: {column_name}\n"
        f"Column description: {column_description}\n"
        f"Row context:\n{chr(10).join(row_lines) if row_lines else '- (none)'}\n\n"
        f"Candidate answers JSON:\n{json.dumps(candidate_payload, ensure_ascii=False, indent=2)}"
    )
    return [
        {
            "role": "system",
            "content": (
                "Return JSON only. Compare generic text, recovered, rescued, and figure candidates against the column contract. "
                "Do not select a figure-derived candidate over strong direct text evidence unless the figure candidate directly "
                "answers the requested field. Reject candidates that are related but answer a different semantic question."
            ),
        },
        {"role": "user", "content": user},
    ]


def _build_compact_figure_catalog(figures: list[dict], max_items: int = 40) -> list[dict]:
    catalog: list[dict] = []
    for figure in figures[:max_items]:
        catalog.append(
            {
                "figure_ref": figure.get("figure_id"),
                "page": figure.get("page_number"),
                "caption": str(figure.get("caption_text") or "")[:700],
                "section_context": figure.get("section_context"),
                "crop_available": bool(figure.get("crop_path")),
                "full_page_available": bool(figure.get("full_page_path")),
            }
        )
    return catalog


def _build_retrieved_snippet_payload(retrieval: Optional[RetrievalResult], max_items: int = 10) -> list[dict]:
    if retrieval is None:
        return []
    snippets: list[dict] = []
    for chunk in retrieval.chunks[:max_items]:
        snippets.append(
            {
                "chunk_type": chunk.chunk_type,
                "figure_ref": chunk.figure_ref,
                "page": chunk.page_number,
                "text": str(chunk.display_text or "")[:500],
            }
        )
    return snippets


def build_figure_planner_prompt(
    *,
    column_name: str,
    column_description: str,
    row_context: dict,
    proposed_value: Optional[str],
    rationale: Optional[str],
    retrieval: Optional[RetrievalResult],
    figures: list[dict],
    row_scope_context: Optional[dict[str, str]] = None,
) -> list[dict]:
    row_lines = []
    for key in ("Title", "Authors", "Publication Year"):
        if row_context.get(key):
            row_lines.append(f"- {key}: {row_context[key]}")
    if row_scope_context:
        for key, val in row_scope_context.items():
            if str(key).strip() and str(val).strip():
                row_lines.append(f"- [Row scope] {key}: {val}")
    payload = {
        "column_name": column_name,
        "column_description": column_description,
        "row_context": row_lines,
        "first_pass": {
            "proposed_value": proposed_value,
            "rationale": rationale,
        },
        "retrieved_snippets": _build_retrieved_snippet_payload(retrieval),
        "figure_catalog": _build_compact_figure_catalog(figures),
    }
    user = (
        "Decide whether image-based figure review is needed for this table cell. "
        "If it is needed, choose the most relevant available figures to inspect. "
        "Select figures that directly answer the cell request; do not select figures merely because they share a related keyword. "
        "Do not request vision for non-visual fields when retrieved text or caption snippets already answer the question. "
        "For text-primary fields, set needs_vision=false unless the text evidence is weak, unclear, contradictory, or missing. "
        "Selected figures must directly answer the requested field, not merely provide background context. "
        "Use full_page when the request depends on layout, panel counting, or full-figure context; otherwise prefer crop. "
        "Select at most two figures. Return JSON only.\n\n"
        f"Planning payload JSON:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )
    return [
        {
            "role": "system",
            "content": (
                "You are a generic figure-review planner for scientific table extraction. "
                "You choose whether vision is needed and which figures should be inspected. "
                "Do not invent figure refs; use only figure_ref values from the catalog."
            ),
        },
        {"role": "user", "content": user},
    ]


# ---------------------------------------------------------------------------
# Field-type helpers (T057a)
# ---------------------------------------------------------------------------

_NARRATIVE_COLUMN_NAME_PATTERN = re.compile(
    r"\b(abstract|notes|comments?|discussion|narrative|limitations|full\s+text)\b",
    re.IGNORECASE,
)

_SYNTHESIS_COLUMN_NAME_PATTERN = re.compile(
    r"\b(summary|conclusions?|rationale|key\s+findings?|main\s+findings?|findings?|"
    r"main\s+.*?\bclaim|author\s+claims?|central\s+claims?|primary\s+claims?|"
    r"key\s+.*?\bmechanism|mechanism|recommendation|implications?|trade[\s-]?offs?|"
    r"contributions?|novelty|advantages?|bottlenecks?|analysis\s+output|"
    r"takeaway)\b",
    re.IGNORECASE,
)

_SYNTHESIS_DESCRIPTION_PATTERN = re.compile(
    r"\b(concise\s+synthesis|factual\s+synthesis|1[\s–-]+2\s+sentences?|2[\s–-]+3\s+sentences?|"
    r"multi[\s-]?sentence|concise\s+summary|author\s+claims?|central\s+claims?|"
    r"primary\s+claims?|trade[\s-]?offs?)\b",
    re.IGNORECASE,
)


def resolve_answer_mode(
    column_name: str,
    column_description: str = "",
    field_type: Optional[SchemaFieldType | str] = None,
    explicit_answer_mode: Optional[AnswerMode | str] = None,
    is_row_scope: bool = False,
) -> AnswerMode:
    """Resolve whether a field expects concise cell values, 1-2 sentence synthesis, or full narrative."""
    coerced_type: Optional[SchemaFieldType] = None
    if isinstance(field_type, SchemaFieldType):
        coerced_type = field_type
    elif field_type:
        try:
            coerced_type = SchemaFieldType(str(field_type).strip().lower())
        except ValueError:
            coerced_type = None

    if is_row_scope or coerced_type in {
        SchemaFieldType.number,
        SchemaFieldType.categorical,
        SchemaFieldType.boolean,
    }:
        return AnswerMode.concise

    if isinstance(explicit_answer_mode, AnswerMode):
        return explicit_answer_mode
    if explicit_answer_mode is not None and str(explicit_answer_mode).strip():
        return AnswerMode(str(explicit_answer_mode).strip().lower())

    col = str(column_name or "")
    desc = str(column_description or "")
    if _NARRATIVE_COLUMN_NAME_PATTERN.search(col):
        return AnswerMode.narrative
    if _SYNTHESIS_COLUMN_NAME_PATTERN.search(col) or _SYNTHESIS_DESCRIPTION_PATTERN.search(desc):
        return AnswerMode.synthesis
    return AnswerMode.concise


def is_long_text_field(
    column_name: str,
    column_description: str = "",
    field_type: Optional[SchemaFieldType] = None,
    answer_mode: Optional[AnswerMode | str] = None,
) -> bool:
    """Return True for synthesis and narrative fields (never structured or short entity/method columns)."""
    return resolve_answer_mode(
        column_name,
        column_description,
        field_type=field_type,
        explicit_answer_mode=answer_mode,
    ) in {AnswerMode.synthesis, AnswerMode.narrative}


def _normalize_numeric_value_form(
    raw_value: Optional[str],
    field_type: Optional[SchemaFieldType],
) -> Optional[NumericValueForm]:
    if field_type != SchemaFieldType.number or not raw_value:
        return None
    try:
        return NumericValueForm(raw_value)
    except ValueError:
        return None


def build_whole_document_context(
    doc_dict: dict,
    max_chars: int,
) -> Optional[str]:
    full_text = str(doc_dict.get("full_text", "") or "").strip()
    if not full_text or len(full_text) > max_chars:
        return None
    return full_text


