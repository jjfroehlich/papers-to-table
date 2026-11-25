"""Batch 3: Retrieval — BM25-lite chunk retrieval from ParsedDocument.

T045 – MVP retrieval chunks (paragraph, section, caption, table_region)
T046 – Contextualized retrieval text + separate display text
T047 – MVP retrieval assembly (top_k=6, neighbor window, canonical reranking, no HyDE)
T048 – Persist retrieval artifacts for inspection

Retrieval text separation is honest:
  - display_text: source-preserving text from the parsed document
  - retrieval_text: conservative contextualized version used for scoring
  - prepared indexes: run-local caches of chunks and lexical scoring metadata
"""

from __future__ import annotations

import hashlib
import json
import math
import pathlib
import re
import unicodedata
from datetime import datetime, timezone
from time import perf_counter
from typing import Optional

from pydantic import BaseModel, Field

from .artifacts import read_json, write_json

_INVALID_FILENAME_CHARS = re.compile(r'[\\/:*?"<>|]')
_COUNT_LIKE_PATTERN = re.compile(
    r"(^\s*#)|\(\s*n\s*\)|\b(how many|number|count|total|sample size|n\s*=)\b",
    re.IGNORECASE,
)
SUPPORTED_RETRIEVAL_MODES = frozenset({"lexical", "hybrid_experimental"})
CANONICAL_TYPED_SCORING_CONTEXT = "chunk_type_section_figure_v1"
CANONICAL_RERANK_PROFILE = "evidence_aware_v1"
PREPARED_RETRIEVAL_INDEX_SCHEMA_VERSION = "prepared_retrieval_index.v1"


def _safe_filename(name: str, max_len: int = 16) -> str:
    """Return a filename-safe version of *name* for all platforms."""
    safe = _INVALID_FILENAME_CHARS.sub("_", name)
    safe = safe.replace(" ", "_")
    safe = re.sub(r"_+", "_", safe).strip("._")
    if not safe:
        safe = "artifact"
    if len(safe) <= max_len:
        return safe
    digest = hashlib.sha1(name.encode("utf-8")).hexdigest()[:10]
    truncated = safe[:max_len].rstrip("._") or "artifact"
    return f"{truncated}_{digest}"


def _document_retrieval_fingerprint(doc_dict: dict) -> str:
    """Fingerprint parsed content that affects retrieval chunks.

    The prepared retrieval index is run-local, but this guard prevents a reused
    run directory from silently loading an index built from different parsed
    text or figure metadata.
    """
    blocks = []
    for block in doc_dict.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        blocks.append(
            {
                "block_id": block.get("block_id"),
                "block_type": block.get("block_type"),
                "text": block.get("text"),
                "page_number": block.get("page_number"),
                "reading_order": block.get("reading_order"),
            }
        )
    figures = []
    for figure in doc_dict.get("figures") or []:
        if not isinstance(figure, dict):
            continue
        figures.append(
            {
                "figure_id": figure.get("figure_id"),
                "figure_ref": figure.get("figure_ref") or figure.get("id"),
                "page_number": figure.get("page_number"),
                "caption": figure.get("caption") or figure.get("caption_text"),
                "nearby_text": figure.get("nearby_text"),
                "section_context": figure.get("section_context"),
            }
        )
    payload = {"blocks": blocks, "figures": figures}
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()

# ---------------------------------------------------------------------------
# Retrieval chunk contract (T045)
# ---------------------------------------------------------------------------

CHUNK_TYPES = frozenset({"paragraph", "section", "caption", "table_region", "abstract", "list_item", "figure"})


class RetrievalChunk(BaseModel):
    """A single typed retrieval unit from a parsed document."""
    chunk_id: str
    source_block_id: str
    chunk_type: str         # paragraph | section | caption | table_region | abstract | list_item | figure
    page_number: int
    reading_order: int

    # T046: keep retrieval text and display text separate
    display_text: str       # source-preserving text for review display
    retrieval_text: str     # contextualized text used for BM25 scoring

    bbox: Optional[list[float]] = None
    provenance: str = "unknown"
    section_context: Optional[str] = None   # heading text of parent section
    is_neighbor: bool = False               # True when included as neighbor window
    figure_ref: Optional[str] = None
    caption_text: Optional[str] = None
    crop_path: Optional[str] = None
    full_page_path: Optional[str] = None


class RetrievalResult(BaseModel):
    """Top-k retrieval result for one (cell, query) pair."""
    run_id: str
    pdf_id: str
    column_name: str
    query: str
    top_k: int
    chunks: list[RetrievalChunk]
    mode: str = "lexical"
    request_mode: str = "baseline"
    policy: dict[str, object] = Field(default_factory=dict)
    stats: dict[str, object] = Field(default_factory=dict)
    rescue_reason: Optional[str] = None
    retrieved_at: str


class RetrievalPolicy(BaseModel):
    query_mode: str = "lexical"
    scoring_profile: str = "bm25_lite"
    heuristic_tags: list[str] = Field(default_factory=list)
    hint_terms: list[str] = Field(default_factory=list)
    allowed_chunk_types: list[str] = Field(default_factory=list)
    include_captions: bool = True
    include_tables: bool = True
    include_neighbor_window: bool = True
    max_neighbor_chunks: int = 4
    top_k: int = 6
    typed_scoring_context: str = CANONICAL_TYPED_SCORING_CONTEXT
    rerank_profile: str = CANONICAL_RERANK_PROFILE
    answer_mode: Optional[str] = None


class RetrievalStats(BaseModel):
    chunk_build_ms: float = 0.0
    idf_build_ms: float = 0.0
    scoring_ms: float = 0.0
    total_ms: float = 0.0
    chunk_count_total: int = 0
    chunk_count_by_type: dict[str, int] = Field(default_factory=dict)
    candidate_chunk_count: int = 0
    selected_chunk_count: int = 0
    neighbor_chunk_count: int = 0
    pinned_anchor_count: int = 0
    chunk_build_count: int = 1
    idf_build_count: int = 1
    cached_index_used: bool = False
    persistent_index_source: Optional[str] = None
    persistent_index_path: Optional[str] = None
    persistent_index_schema_version: Optional[str] = None
    persistent_index_build_ms: float = 0.0
    persistent_index_load_ms: float = 0.0
    persistent_index_load_error: Optional[str] = None
    rerank_profile: str = CANONICAL_RERANK_PROFILE
    rerank_ms: float = 0.0
    rerank_changed_count: int = 0


class RetrievalPreparedIndex(BaseModel):
    all_chunks: list[RetrievalChunk]
    candidate_chunks: list[RetrievalChunk]
    chunk_count_by_type: dict[str, int]
    avgdl: float
    idf: dict[str, float]


# ---------------------------------------------------------------------------
# Chunk building (T045)
# ---------------------------------------------------------------------------

def _to_block_chunk_type(block_type: str) -> str:
    """Map ParsedDocument block_type to RetrievalChunk chunk_type."""
    mapping = {
        "paragraph": "paragraph",
        "heading": "section",
        "section_heading": "section",
        "caption": "caption",
        "table_region": "table_region",
        "abstract": "abstract",
        "list_item": "list_item",
        "reference": "paragraph",   # treat references as paragraphs
        "unknown": "paragraph",
    }
    return mapping.get(block_type, "paragraph")


def _apply_typed_scoring_context(chunks: list[RetrievalChunk]) -> list[RetrievalChunk]:
    contextualized: list[RetrievalChunk] = []
    for chunk in chunks:
        marker_parts = [f"[Chunk type: {chunk.chunk_type}]"]
        if chunk.section_context:
            marker_parts.append(f"[Section: {chunk.section_context}]")
        if chunk.figure_ref:
            marker_parts.append(f"[Figure: {chunk.figure_ref}]")
        if chunk.chunk_type == "table_region":
            marker_parts.append("[Table]")
        retrieval_text = " ".join([*marker_parts, chunk.retrieval_text]).strip()
        contextualized.append(chunk.model_copy(update={"retrieval_text": retrieval_text}))
    return contextualized


_ABSTRACT_HEADING_PATTERN = re.compile(r"^(?:abstract|summary)\b", re.IGNORECASE)
_ABSTRACT_PREFIX_PATTERN = re.compile(r"^abstract\s*[:.\-\s]", re.IGNORECASE)
_TABLE_SPLIT_MIN_CHARS = 900
_TABLE_ROWS_PER_CHUNK = 8
_MD_TABLE_SEP_RE = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(?:\|\s*:?-{2,}:?\s*)+\|?\s*$")
_ENUMERATED_SCOPE_HEADING_RE = re.compile(
    r"^(?:experiment|study|trial|cohort|case|part|phase|dataset|sample|site|model|experiment\s+series)\s+"
    r"(?:[0-9]+[a-z]?|[ivx]+|[a-z])\b",
    re.IGNORECASE,
)
_TOP_LEVEL_RESET_HEADING_RE = re.compile(
    r"^(?:general\s+discussion|discussion|conclusions?|acknowledg(?:e)?ments?|references|bibliography|"
    r"supplementary|appendix|supporting\s+information|data\s+availability)\b",
    re.IGNORECASE,
)
_MAJOR_SECTION_HEADING_RE = re.compile(
    r"^(?:(?:\d+\.\s+(?!\d))|(?:introduction|background|methods?|materials?\s+and\s+methods?|"
    r"experimental(?:\s+section|\s+procedure|\s+methods?)?|results?(?:\s+and\s+discussion)?|"
    r"discussion|conclusions?|supplementary))",
    re.IGNORECASE,
)


def _is_abstract_heading(text: Optional[str]) -> bool:
    if not text:
        return False
    cleaned = text.strip()
    return len(cleaned) <= 40 and bool(_ABSTRACT_HEADING_PATTERN.match(cleaned))


def _is_bare_section_stub(chunk: RetrievalChunk) -> bool:
    """True for ultra-short structural heading stubs like 'Methods' or 'Results'."""
    if chunk.chunk_type != "section":
        return False
    text = (chunk.display_text or "").strip()
    return len(text) < 40 and not any(ch.isdigit() for ch in text)


def _split_table_block_into_subtables(
    display_text: str,
    *,
    min_chars: int = _TABLE_SPLIT_MIN_CHARS,
    rows_per_chunk: int = _TABLE_ROWS_PER_CHUNK,
) -> list[str]:
    """Split large Markdown pipe tables into compact header-bound subtable chunks.

    Each subtable preserves the table preamble/caption (when short) and the exact
    header + separator lines so every data row retains its column headers while
    avoiding BM25 length-normalization penalties on multi-kilobyte tables.
    """
    text = (display_text or "").strip()
    if len(text) < min_chars or "|" not in text:
        return [text] if text else []

    lines = text.splitlines()
    sep_idx: Optional[int] = None
    for i in range(1, len(lines)):
        if _MD_TABLE_SEP_RE.match(lines[i]) and "|" in lines[i - 1]:
            sep_idx = i
            break
    if sep_idx is None:
        return [text]

    # Collect contiguous header lines directly above separator, plus any preceding caption/preamble
    header_start = sep_idx - 1
    while header_start > 0 and "|" in lines[header_start - 1]:
        header_start -= 1
    preamble_lines = [ln.strip() for ln in lines[:header_start] if ln.strip()]
    header_lines = lines[header_start : sep_idx + 1]

    # Collect pipe-table data rows and any trailing footnote lines
    data_rows: list[str] = []
    trailing_lines: list[str] = []
    in_table = True
    for ln in lines[sep_idx + 1 :]:
        if in_table and "|" in ln:
            data_rows.append(ln)
        elif ln.strip():
            in_table = False
            trailing_lines.append(ln)

    if len(data_rows) <= rows_per_chunk:
        return [text]

    preamble = "\n".join(preamble_lines).strip()
    if len(preamble) > 300:
        preamble = preamble[:297].rstrip() + "..."
    header_block = "\n".join(header_lines)
    prefix = f"{preamble}\n\n{header_block}" if preamble else header_block

    subtables: list[str] = []
    for start in range(0, len(data_rows), rows_per_chunk):
        batch = data_rows[start : start + rows_per_chunk]
        body = f"{prefix}\n" + "\n".join(batch)
        if start + rows_per_chunk >= len(data_rows) and trailing_lines:
            body = body + "\n\n" + "\n".join(trailing_lines)
        subtables.append(body.strip())
    return subtables or [text]


def _update_section_hierarchy(
    heading_text: str,
    parent_section: Optional[str],
    parent_is_enumerated: bool,
) -> tuple[Optional[str], bool, Optional[str]]:
    """Maintain a domain-general 2-level section hierarchy (e.g. 'Experiment 2 > Participants')."""
    heading = re.sub(r"\s+", " ", (heading_text or "").strip())
    if not heading:
        return parent_section, parent_is_enumerated, parent_section

    if _ENUMERATED_SCOPE_HEADING_RE.match(heading):
        return heading, True, heading
    if _TOP_LEVEL_RESET_HEADING_RE.match(heading):
        return heading, False, heading
    if _MAJOR_SECTION_HEADING_RE.match(heading):
        if parent_is_enumerated and parent_section:
            combined = f"{parent_section} > {heading}"
            return parent_section, True, combined[:160]
        return heading, False, heading

    if parent_section and heading.casefold() != parent_section.casefold():
        combined = f"{parent_section} > {heading}"
        return parent_section, parent_is_enumerated, combined[:160]
    return parent_section, parent_is_enumerated, heading


def build_chunks_from_parsed_doc(doc_dict: dict) -> list[RetrievalChunk]:
    """Build retrieval chunks from a ParsedDocument dict.

    Produces one chunk per block (or header-bound subtable chunks for large
    Markdown tables), mapping block_type to chunk_type and attaching 2-level
    hierarchical section context to each chunk.
    """
    blocks = doc_dict.get("blocks", [])
    if not blocks:
        return []

    chunks: list[RetrievalChunk] = []
    parent_section: Optional[str] = None
    parent_is_enumerated = False
    current_section: Optional[str] = None
    abstract_paragraphs_seen = 0

    # Sort by reading_order to maintain order for section tracking
    sorted_blocks = sorted(blocks, key=lambda b: b.get("reading_order", 0))

    for idx, block in enumerate(sorted_blocks):
        block_type = block.get("block_type", "unknown")
        chunk_type = _to_block_chunk_type(block_type)
        page_number = int(block.get("page_number", 1) or 1)

        # Update 2-level section context when we encounter a heading
        if block_type in ("heading", "section_heading"):
            heading_text = block.get("text", "").strip()
            parent_section, parent_is_enumerated, current_section = _update_section_hierarchy(
                heading_text,
                parent_section,
                parent_is_enumerated,
            )
            abstract_paragraphs_seen = 0

        display_text = block.get("text", "").strip()
        if not display_text:
            continue

        # Reclassify page 1-2 abstract paragraphs even on cached/legacy parsed_document.json
        if chunk_type == "paragraph" and page_number <= 2:
            if (
                (_is_abstract_heading(current_section) and abstract_paragraphs_seen < 3)
                or (page_number == 1 and _ABSTRACT_PREFIX_PATTERN.match(display_text))
            ):
                chunk_type = "abstract"
                abstract_paragraphs_seen += 1

        # Split large Markdown tables into compact header-bound subtable chunks
        if chunk_type == "table_region":
            subtables = _split_table_block_into_subtables(display_text)
        else:
            subtables = [display_text]

        base_block_id = block.get("block_id", str(idx))
        for sub_idx, sub_text in enumerate(subtables):
            if current_section and block_type not in ("heading", "section_heading"):
                retrieval_text = f"[Section: {current_section}] {sub_text}"
            else:
                retrieval_text = sub_text

            chunk_id = (
                f"chunk_{base_block_id}_sub_{sub_idx}"
                if len(subtables) > 1
                else f"chunk_{base_block_id}"
            )
            chunk = RetrievalChunk(
                chunk_id=chunk_id,
                source_block_id=base_block_id,
                chunk_type=chunk_type,
                page_number=block.get("page_number", 1),
                reading_order=block.get("reading_order", idx),
                display_text=sub_text,
                retrieval_text=retrieval_text,
                bbox=block.get("bbox"),
                provenance=block.get("provenance", "unknown"),
                section_context=current_section,
                is_neighbor=False,
            )
            chunks.append(chunk)

    figure_order_base = (
        max((int(block.get("reading_order", 0) or 0) for block in sorted_blocks), default=0) + 1
    )
    caption_by_id = {
        str(block.get("block_id")): block
        for block in sorted_blocks
        if str(block.get("block_type") or "") == "caption"
    }
    for fig_idx, figure in enumerate(doc_dict.get("figures", []) or []):
        if not isinstance(figure, dict):
            continue
        figure_ref = str(figure.get("figure_id") or figure.get("id") or f"figure_{fig_idx + 1}").strip()
        caption_text = str(figure.get("caption_text") or "").strip()
        caption_block_id = figure.get("caption_block_id")
        caption_block = caption_by_id.get(str(caption_block_id)) if caption_block_id is not None else None
        if not caption_text and caption_block is not None:
            caption_text = str(caption_block.get("text") or "").strip()
        if not caption_text and not figure_ref:
            continue
        page_number = int(figure.get("page_number") or (caption_block or {}).get("page_number") or 1)
        reading_order = int(
            figure.get("reading_order")
            or (caption_block or {}).get("reading_order")
            or (figure_order_base + fig_idx)
        )
        display_text = caption_text or figure_ref
        retrieval_parts = [f"[Figure: {figure_ref}]"]
        if caption_text:
            retrieval_parts.append(caption_text)
        if figure.get("nearby_text"):
            retrieval_parts.append(str(figure.get("nearby_text")).strip())
        retrieval_text = " ".join(part for part in retrieval_parts if part).strip()
        chunks.append(
            RetrievalChunk(
                chunk_id=f"chunk_figure_{_safe_filename(figure_ref, max_len=40)}_{fig_idx}",
                source_block_id=str(caption_block_id or figure_ref or fig_idx),
                chunk_type="figure",
                page_number=page_number,
                reading_order=reading_order,
                display_text=display_text or retrieval_text,
                retrieval_text=retrieval_text or display_text,
                bbox=figure.get("bbox"),
                provenance=str(figure.get("provenance") or "figure"),
                section_context=str(figure.get("section_context") or "") or None,
                is_neighbor=False,
                figure_ref=figure_ref or None,
                caption_text=caption_text or None,
                crop_path=figure.get("crop_path"),
                full_page_path=figure.get("full_page_path"),
            )
        )

    return _apply_typed_scoring_context(chunks)


# ---------------------------------------------------------------------------
# BM25-lite scoring (T047)
# ---------------------------------------------------------------------------

def _tokenize(text: str) -> list[str]:
    """Simple whitespace + punctuation tokenizer."""
    text = unicodedata.normalize("NFKD", text.lower())
    return re.findall(r"[a-z0-9]+", text)


def _unique_terms(terms: list[str]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for term in terms:
        token = term.strip().lower()
        if not token or token in seen:
            continue
        seen.add(token)
        ordered.append(token)
    return ordered


def _build_retrieval_query_policy(column_name: str, column_description: str) -> RetrievalPolicy:
    combined = f"{column_name} {column_description}".lower()
    hints: list[str] = []
    heuristic_tags: list[str] = []

    if _COUNT_LIKE_PATTERN.search(combined):
        heuristic_tags.append("count_like")
        hints.extend([
            "count",
            "total",
            "number",
            "sample",
            "samples",
            "tested",
            "evaluated",
            "included",
            "measured",
        ])

    hint_terms = _unique_terms(hints)
    return RetrievalPolicy(
        query_mode="lexical_with_hints" if hint_terms else "lexical",
        heuristic_tags=heuristic_tags,
        hint_terms=hint_terms,
    )


def build_retrieval_query(
    column_name: str,
    column_description: str,
    row_scope_context: Optional[dict[str, str]] = None,
) -> str:
    """Build a retrieval query with light field-aware and row-scope expansion.

    The expansion is intentionally lexical and conservative. It helps columns whose
    user-facing wording does not closely match how papers describe the answer, and
    scopes retrieval to a specific experiment, cohort, arm, or claim when provided.
    """
    base_query = f"{column_name}: {column_description}".strip()
    parts = [base_query]
    if row_scope_context:
        scope_pairs = [
            f"{k}={v}"
            for k, v in row_scope_context.items()
            if str(k).strip() and str(v).strip()
        ]
        if scope_pairs:
            parts.append("Row scope: " + "; ".join(scope_pairs))
    hint_terms = _build_retrieval_query_policy(column_name, column_description).hint_terms
    if hint_terms:
        parts.append(f"Retrieval hints: {' '.join(hint_terms)}")

    return "\n".join(parts)


def _build_retrieval_query_with_policy(
    column_name: str,
    column_description: str,
    row_scope_context: Optional[dict[str, str]] = None,
) -> tuple[str, RetrievalPolicy]:
    policy = _build_retrieval_query_policy(column_name, column_description)
    query = build_retrieval_query(
        column_name,
        column_description,
        row_scope_context=row_scope_context,
    )
    return query, policy


def _build_idf(chunks: list[RetrievalChunk]) -> dict[str, float]:
    """Compute IDF for each term across the chunk corpus."""
    N = len(chunks)
    if N == 0:
        return {}
    df: dict[str, int] = {}
    for chunk in chunks:
        terms = set(_tokenize(chunk.retrieval_text))
        for t in terms:
            df[t] = df.get(t, 0) + 1
    return {t: math.log((N - n + 0.5) / (n + 0.5) + 1.0) for t, n in df.items()}


def _bm25_score(
    query_terms: list[str],
    chunk_text: str,
    idf: dict[str, float],
    k1: float = 1.5,
    b: float = 0.75,
    avgdl: float = 100.0,
) -> float:
    tokens = _tokenize(chunk_text)
    dl = len(tokens) or 1
    tf_map: dict[str, int] = {}
    for t in tokens:
        tf_map[t] = tf_map.get(t, 0) + 1

    score = 0.0
    for term in query_terms:
        if term not in idf:
            continue
        tf = tf_map.get(term, 0)
        idf_val = idf[term]
        score += idf_val * (tf * (k1 + 1)) / (tf + k1 * (1 - b + b * dl / avgdl))
    return score


def _coverage_score(query_terms: list[str], chunk_text: str) -> float:
    if not query_terms:
        return 0.0
    query_vocab = set(query_terms)
    chunk_vocab = set(_tokenize(chunk_text))
    if not chunk_vocab:
        return 0.0
    return len(query_vocab & chunk_vocab) / len(query_vocab)


def _score_chunks_with_metadata(
    query: str,
    chunks: list[RetrievalChunk],
    retrieval_mode: str = "lexical",
    *,
    precomputed_idf: dict[str, float] | None = None,
    precomputed_avgdl: float | None = None,
) -> tuple[list[tuple[float, RetrievalChunk]], dict[str, float]]:
    if not chunks:
        return [], {"idf_build_ms": 0.0, "scoring_ms": 0.0}

    if retrieval_mode not in SUPPORTED_RETRIEVAL_MODES:
        retrieval_mode = "lexical"

    query_terms = _tokenize(query)
    if not query_terms:
        return [(0.0, c) for c in chunks], {"idf_build_ms": 0.0, "scoring_ms": 0.0}

    if precomputed_idf is None:
        idf_started = perf_counter()
        idf = _build_idf(chunks)
        idf_build_ms = (perf_counter() - idf_started) * 1000.0
    else:
        idf = precomputed_idf
        idf_build_ms = 0.0

    if precomputed_avgdl is None:
        total_len = sum(len(_tokenize(c.retrieval_text)) for c in chunks)
        avgdl = total_len / len(chunks) if chunks else 100.0
    else:
        avgdl = precomputed_avgdl

    scoring_started = perf_counter()
    base_scores = [
        (_bm25_score(query_terms, c.retrieval_text, idf, avgdl=avgdl), c)
        for c in chunks
    ]
    if retrieval_mode == "hybrid_experimental":
        max_bm25 = max((score for score, _ in base_scores), default=0.0)
        scored = []
        for bm25_score, chunk in base_scores:
            bm25_component = (bm25_score / max_bm25) if max_bm25 > 0 else 0.0
            coverage_component = _coverage_score(query_terms, chunk.retrieval_text)
            scored.append(((bm25_component * 0.7) + (coverage_component * 0.3), chunk))
    else:
        scored = base_scores

    scored.sort(key=lambda x: -x[0])
    scoring_ms = (perf_counter() - scoring_started) * 1000.0
    return scored, {
        "idf_build_ms": round(idf_build_ms, 3),
        "scoring_ms": round(scoring_ms, 3),
    }


def score_chunks(
    query: str,
    chunks: list[RetrievalChunk],
    retrieval_mode: str = "lexical",
) -> list[tuple[float, RetrievalChunk]]:
    """Score chunks against a query using the configured retrieval mode."""
    scored, _metadata = _score_chunks_with_metadata(query, chunks, retrieval_mode=retrieval_mode)
    return scored


_PAREN_UNIT_RE = re.compile(
    r"\(\s*(?:%|n|°[cfk]?|[a-zµμω]{1,6}(?:\s*/\s*[a-z0-9µμ°²³^−-]{1,6})?)\s*\)",
    re.IGNORECASE,
)
_NUMERIC_EVIDENCE_VALUE_RE = re.compile(
    r"(?:^|[\s(\[~≈<>≤≥±])[-+]?\d+(?:,\d{3})*(?:\.\d+)?"
    r"(?:\s*(?:%|°[CFK]?|[A-Za-zµμΩ][A-Za-z0-9µμ°/%^−-]{0,8}))?(?=$|[\s),.;:])"
)


def _looks_numeric_query(query: str, *, field_type: Optional[str] = None) -> bool:
    if field_type and str(field_type).strip().lower() in {"number", "numeric"}:
        return True
    if _PAREN_UNIT_RE.search(query):
        return True
    return bool(
        re.search(
            r"\b(number|count|total|mean|median|average|min|minimum|max|maximum|highest|lowest|best|"
            r"length|width|height|size|area|volume|mass|weight|unit|rate|ratio|efficiency|yield|"
            r"percent|percentage|capacity|strength|density|temperature|pressure|voltage|current|"
            r"power|energy|thickness|diameter|distance|duration|time|age|dose|concentration|"
            r"frequency|score|index|cost|price|fold)\b",
            query,
            re.IGNORECASE,
        )
    )


def _looks_visual_query(query: str) -> bool:
    return bool(
        re.search(
            r"\b(fig(?:ure)?\.?|panel|plot|chart|graph|diagram|schematic|image|microscopy|"
            r"micrograph|visual|spectrum|diffractogram|chromatogram|gel|map|heatmap|curve|"
            r"photograph|flowchart)\b",
            query,
            re.IGNORECASE,
        )
    )


def _looks_identifier_query(query: str) -> bool:
    return bool(
        re.search(
            r"\b(identifier|id|code|model|method|platform|protocol|system|architecture|"
            r"material|alloy|compound|species|software|tool|version|name)\b",
            query,
            re.IGNORECASE,
        )
    )


_SYNTHESIS_PRIORITY_SECTION_RE = re.compile(
    r"\b(?:conclusions?|concluding\s+remarks?|discussion|general\s+discussion|"
    r"summary|limitations?|future\s+(?:work|directions?)|implications?|outlook)\b",
    re.IGNORECASE,
)
_SYNTHESIS_CLOSING_SECTION_RE = re.compile(
    r"\b(?:conclusions?|concluding\s+remarks?|summary|limitations?)\b",
    re.IGNORECASE,
)
_INTRO_SECTION_RE = re.compile(
    r"\b(?:introduction|background)\b",
    re.IGNORECASE,
)
_INTRO_THESIS_CUE_RE = re.compile(
    r"\b(?:here\s+we\s+(?:show|demonstrate|present|propose|report|introduce|develop|"
    r"investigate|examine|test|find|evaluate|analy[sz]e)|"
    r"in\s+this\s+(?:study|paper|work|article|report),?\s+we\b|"
    r"our\s+(?:results|findings|study|work|analysis)\s+(?:show|demonstrate|reveal|suggest|indicate|provide))\b",
    re.IGNORECASE,
)
_LOW_VALUE_BACKMATTER_SECTION_RE = re.compile(
    r"\b(?:references|bibliography|acknowledg(?:e)?ments?|"
    r"supplementary(?:\s+(?:information|materials?|tables?|figures?|data|files?|notes?))?|"
    r"supporting\s+information|author\s+contributions?|funding|"
    r"competing\s+interests?|conflict\s+of\s+interest|data\s+availability|"
    r"code\s+availability|ethics\s+statement)\b",
    re.IGNORECASE,
)


def _normalize_answer_mode(answer_mode: Optional[str]) -> Optional[str]:
    if answer_mode is None:
        return None
    raw = answer_mode.value if hasattr(answer_mode, "value") else str(answer_mode)
    cleaned = raw.strip().lower()
    return cleaned or None


def _is_synthesis_mode(answer_mode: Optional[str]) -> bool:
    return _normalize_answer_mode(answer_mode) in {"synthesis", "narrative"}


def _find_intro_closing_chunk(candidate_chunks: list[RetrievalChunk]) -> Optional[RetrievalChunk]:
    intro_chunks = [
        c
        for c in candidate_chunks
        if c.chunk_type in {"paragraph", "list_item"}
        and c.section_context
        and _INTRO_SECTION_RE.search(c.section_context)
        and not _LOW_VALUE_BACKMATTER_SECTION_RE.search(c.section_context)
    ]
    if not intro_chunks:
        return None
    intro_chunks.sort(key=lambda c: (c.page_number, c.reading_order))
    tail_start = max(0, len(intro_chunks) - 2)
    for chunk in reversed(intro_chunks[tail_start:]):
        if _INTRO_THESIS_CUE_RE.search(chunk.display_text):
            return chunk
    return intro_chunks[-1]


def _select_synthesis_thesis_anchors(candidate_chunks: list[RetrievalChunk]) -> list[RetrievalChunk]:
    """Select up to 3 deduplicated structural thesis anchors for synthesis/narrative retrieval.

    Anchors (when present in the document):
      1. Abstract chunk
      2. Closing chunk of Introduction (where thesis claims typically appear)
      3. Closing chunk of Conclusion/Summary/Limitations, or opening chunk of Discussion
    """
    anchors: list[RetrievalChunk] = []
    seen_ids: set[str] = set()

    def _add(chunk: Optional[RetrievalChunk]) -> None:
        if chunk is not None and chunk.chunk_id not in seen_ids:
            seen_ids.add(chunk.chunk_id)
            anchors.append(chunk)

    # 1. Abstract chunk
    abstract_chunks = [
        c
        for c in candidate_chunks
        if c.chunk_type == "abstract"
        or (
            c.chunk_type == "paragraph"
            and c.section_context
            and _is_abstract_heading(c.section_context)
        )
    ]
    if abstract_chunks:
        abstract_chunks.sort(key=lambda c: (c.page_number, c.reading_order))
        _add(abstract_chunks[0])

    # 2. Closing chunk of Introduction
    _add(_find_intro_closing_chunk(candidate_chunks))

    # 3. Discussion / Conclusion / Limitations anchor
    synthesis_section_chunks = [
        c
        for c in candidate_chunks
        if c.chunk_id not in seen_ids
        and c.chunk_type in {"paragraph", "list_item"}
        and c.section_context
        and _SYNTHESIS_PRIORITY_SECTION_RE.search(c.section_context)
        and not _LOW_VALUE_BACKMATTER_SECTION_RE.search(c.section_context)
    ]
    if synthesis_section_chunks:
        synthesis_section_chunks.sort(key=lambda c: (c.page_number, c.reading_order))
        closing_chunks = [
            c
            for c in synthesis_section_chunks
            if c.section_context and _SYNTHESIS_CLOSING_SECTION_RE.search(c.section_context)
        ]
        if closing_chunks:
            _add(closing_chunks[-1])
        else:
            _add(synthesis_section_chunks[0])

    return anchors[:3]


def _evidence_aware_boost(
    query: str,
    chunk: RetrievalChunk,
    *,
    field_type: Optional[str] = None,
    answer_mode: Optional[str] = None,
    is_intro_closing: bool = False,
) -> float:
    text = f"{chunk.display_text} {chunk.retrieval_text}"
    boost = 0.0
    numeric_query = _looks_numeric_query(query, field_type=field_type)
    if numeric_query and _NUMERIC_EVIDENCE_VALUE_RE.search(text):
        boost += 0.12
    if numeric_query and chunk.chunk_type == "table_region":
        boost += 0.10
    if _looks_visual_query(query) and chunk.chunk_type in {"caption", "figure"}:
        boost += 0.10
    if _looks_identifier_query(query) and re.search(
        r"\b(?:[A-Z]{2,}[A-Za-z0-9-]*|[A-Za-z]+-[A-Za-z0-9-]+|[A-Za-z]*\d[A-Za-z0-9-]*)\b",
        chunk.display_text,
    ):
        boost += 0.05

    section_text = str(chunk.section_context or "")
    if _is_synthesis_mode(answer_mode):
        if section_text and _LOW_VALUE_BACKMATTER_SECTION_RE.search(section_text):
            boost -= 0.08
        elif chunk.chunk_type == "abstract" or (
            section_text and _SYNTHESIS_PRIORITY_SECTION_RE.search(section_text)
        ):
            boost += 0.10
        elif (
            section_text
            and _INTRO_SECTION_RE.search(section_text)
            and (is_intro_closing or _INTRO_THESIS_CUE_RE.search(chunk.display_text))
        ):
            boost += 0.06
    elif chunk.chunk_type in {"abstract", "section"}:
        boost -= 0.02
    return boost


def _rerank_scored_chunks(
    query: str,
    scored: list[tuple[float, RetrievalChunk]],
    *,
    top_k: int,
    field_type: Optional[str] = None,
    answer_mode: Optional[str] = None,
) -> tuple[list[tuple[float, RetrievalChunk]], dict[str, float | int | str]]:
    if not scored:
        return scored, {
            "rerank_profile": CANONICAL_RERANK_PROFILE,
            "rerank_ms": 0.0,
            "rerank_changed_count": 0,
        }

    started = perf_counter()
    before_ids = [chunk.chunk_id for _, chunk in scored[:top_k]]
    intro_closing_id: Optional[str] = None
    if _is_synthesis_mode(answer_mode):
        intro_closing = _find_intro_closing_chunk([chunk for _, chunk in scored])
        intro_closing_id = intro_closing.chunk_id if intro_closing is not None else None
    adjusted = [
        (
            score
            + _evidence_aware_boost(
                query,
                chunk,
                field_type=field_type,
                answer_mode=answer_mode,
                is_intro_closing=(intro_closing_id is not None and chunk.chunk_id == intro_closing_id),
            ),
            chunk,
        )
        for score, chunk in scored
    ]
    adjusted.sort(key=lambda item: -item[0])
    after_ids = [chunk.chunk_id for _, chunk in adjusted[:top_k]]
    changed = sum(1 for before, after in zip(before_ids, after_ids) if before != after)
    return adjusted, {
        "rerank_profile": CANONICAL_RERANK_PROFILE,
        "rerank_ms": round((perf_counter() - started) * 1000.0, 3),
        "rerank_changed_count": changed,
    }


# ---------------------------------------------------------------------------
# Neighbor-window expansion (T047)
# ---------------------------------------------------------------------------

def _add_neighbor_window(
    selected_ids: set[str],
    all_chunks: list[RetrievalChunk],
    *,
    selected_order: Optional[list[str]] = None,
    max_neighbors: Optional[int] = 4,
) -> list[RetrievalChunk]:
    """Add immediate neighbors (prev/next by reading_order) for top selected chunks.

    Expands in rank order when selected_order is provided, caps added neighbors
    at max_neighbors (when not None), and skips bare section heading stubs.
    Returns a de-duplicated, reading-order-sorted list with is_neighbor=True
    on added neighbors.
    """
    if max_neighbors is not None and max_neighbors <= 0:
        combined = [c for c in all_chunks if c.chunk_id in selected_ids]
        combined.sort(key=lambda c: (c.page_number, c.reading_order))
        return combined

    by_order = {c.reading_order: c for c in all_chunks}
    by_id = {c.chunk_id: c for c in all_chunks}
    orders = sorted(by_order.keys())
    order_idx = {o: i for i, o in enumerate(orders)}

    if selected_order:
        ordered_selected_orders = [
            by_id[cid].reading_order for cid in selected_order if cid in by_id and cid in selected_ids
        ]
    else:
        ordered_selected_orders = [
            c.reading_order for c in all_chunks if c.chunk_id in selected_ids
        ]

    result_ids: set[str] = set(selected_ids)
    neighbor_chunks: list[RetrievalChunk] = []

    for sel_order in ordered_selected_orders:
        if max_neighbors is not None and len(neighbor_chunks) >= max_neighbors:
            break
        idx = order_idx.get(sel_order, -1)
        if idx < 0:
            continue
        for neighbor_idx in (idx - 1, idx + 1):
            if max_neighbors is not None and len(neighbor_chunks) >= max_neighbors:
                break
            if 0 <= neighbor_idx < len(orders):
                neighbor = by_order[orders[neighbor_idx]]
                if neighbor.chunk_id not in result_ids and not _is_bare_section_stub(neighbor):
                    result_ids.add(neighbor.chunk_id)
                    neighbor_chunks.append(
                        neighbor.model_copy(update={"is_neighbor": True})
                    )

    combined = [c for c in all_chunks if c.chunk_id in selected_ids] + neighbor_chunks
    combined.sort(key=lambda c: (c.page_number, c.reading_order))
    return combined


# ---------------------------------------------------------------------------
# Main retrieval entry point (T047)
# ---------------------------------------------------------------------------

def _retrieve_with_metadata(
    query: str,
    doc_dict: dict,
    top_k: int = 6,
    include_captions: bool = True,
    include_tables: bool = True,
    include_neighbor_window: bool = True,
    max_neighbor_chunks: int = 4,
    retrieval_mode: str = "lexical",
    prepared_index: RetrievalPreparedIndex | None = None,
    used_cached_index: bool = False,
    field_type: Optional[str] = None,
    answer_mode: Optional[str] = None,
) -> tuple[list[RetrievalChunk], RetrievalStats]:
    """Retrieve top-k relevant chunks from a ParsedDocument dict with stats.

    T047:
    - top_k = 6 default
    - captions and tables included when relevant
    - one neighbor window added per selected chunk
    - canonical evidence-aware reranking after lexical scoring
    - NO HyDE or query expansion
    """
    total_started = perf_counter()
    if prepared_index is None:
        chunk_started = perf_counter()
        all_chunks = build_chunks_from_parsed_doc(doc_dict)
        chunk_build_ms = (perf_counter() - chunk_started) * 1000.0
    else:
        all_chunks = prepared_index.all_chunks
        chunk_build_ms = 0.0
    if not all_chunks:
        return [], RetrievalStats(chunk_build_ms=round(chunk_build_ms, 3), total_ms=round((perf_counter() - total_started) * 1000.0, 3))

    if prepared_index is None:
        chunk_count_by_type: dict[str, int] = {}
        for chunk in all_chunks:
            chunk_count_by_type[chunk.chunk_type] = chunk_count_by_type.get(chunk.chunk_type, 0) + 1

        allowed_types = {"paragraph", "section", "abstract", "list_item", "figure"}
        if include_captions:
            allowed_types.add("caption")
        if include_tables:
            allowed_types.add("table_region")

        candidate_chunks = [c for c in all_chunks if c.chunk_type in allowed_types and not _is_bare_section_stub(c)]
        if not candidate_chunks:
            candidate_chunks = all_chunks
        idf = _build_idf(candidate_chunks)
        total_len = sum(len(_tokenize(c.retrieval_text)) for c in candidate_chunks)
        avgdl = total_len / len(candidate_chunks) if candidate_chunks else 100.0
    else:
        chunk_count_by_type = dict(prepared_index.chunk_count_by_type)
        candidate_chunks = prepared_index.candidate_chunks or prepared_index.all_chunks
        idf = prepared_index.idf
        avgdl = prepared_index.avgdl

    scored, scoring_meta = _score_chunks_with_metadata(
        query,
        candidate_chunks,
        retrieval_mode=retrieval_mode,
        precomputed_idf=idf,
        precomputed_avgdl=avgdl,
    )
    scored, rerank_meta = _rerank_scored_chunks(
        query,
        scored,
        top_k=top_k,
        field_type=field_type,
        answer_mode=answer_mode,
    )
    pinned_anchors: list[RetrievalChunk] = []
    if _is_synthesis_mode(answer_mode) and top_k >= 8:
        pinned_anchors = _select_synthesis_thesis_anchors(candidate_chunks)
    if pinned_anchors:
        pinned_ids = {c.chunk_id for c in pinned_anchors}
        remaining_slots = max(0, top_k - len(pinned_anchors))
        ranked_non_pinned = [chunk for _, chunk in scored if chunk.chunk_id not in pinned_ids]
        top_chunks = ranked_non_pinned[:remaining_slots] + pinned_anchors
    else:
        top_chunks = [chunk for _, chunk in scored[:top_k]]
    selected_ids = {c.chunk_id for c in top_chunks}

    if include_neighbor_window:
        result = _add_neighbor_window(
            selected_ids,
            all_chunks,
            selected_order=[c.chunk_id for c in top_chunks],
            max_neighbors=max_neighbor_chunks,
        )
    else:
        result = sorted(top_chunks, key=lambda c: (c.page_number, c.reading_order))

    neighbor_chunk_count = sum(1 for chunk in result if chunk.is_neighbor)
    stats = RetrievalStats(
        chunk_build_ms=round(chunk_build_ms, 3),
        idf_build_ms=scoring_meta["idf_build_ms"],
        scoring_ms=scoring_meta["scoring_ms"],
        total_ms=round((perf_counter() - total_started) * 1000.0, 3),
        chunk_count_total=len(all_chunks),
        chunk_count_by_type=chunk_count_by_type,
        candidate_chunk_count=len(candidate_chunks),
        selected_chunk_count=len(top_chunks),
        neighbor_chunk_count=neighbor_chunk_count,
        pinned_anchor_count=len(pinned_anchors),
        chunk_build_count=0 if used_cached_index else 1,
        idf_build_count=0 if used_cached_index else 1,
        cached_index_used=used_cached_index,
        rerank_profile=str(rerank_meta["rerank_profile"]),
        rerank_ms=float(rerank_meta["rerank_ms"]),
        rerank_changed_count=int(rerank_meta["rerank_changed_count"]),
    )
    return result, stats


def prepare_retrieval_index(
    doc_dict: dict,
    *,
    include_captions: bool = True,
    include_tables: bool = True,
) -> RetrievalPreparedIndex:
    all_chunks = build_chunks_from_parsed_doc(doc_dict)
    chunk_count_by_type: dict[str, int] = {}
    for chunk in all_chunks:
        chunk_count_by_type[chunk.chunk_type] = chunk_count_by_type.get(chunk.chunk_type, 0) + 1

    allowed_types = {"paragraph", "section", "abstract", "list_item", "figure"}
    if include_captions:
        allowed_types.add("caption")
    if include_tables:
        allowed_types.add("table_region")

    candidate_chunks = [chunk for chunk in all_chunks if chunk.chunk_type in allowed_types and not _is_bare_section_stub(chunk)]
    if not candidate_chunks:
        candidate_chunks = all_chunks

    idf = _build_idf(candidate_chunks)
    total_len = sum(len(_tokenize(chunk.retrieval_text)) for chunk in candidate_chunks)
    avgdl = total_len / len(candidate_chunks) if candidate_chunks else 100.0
    return RetrievalPreparedIndex(
        all_chunks=all_chunks,
        candidate_chunks=candidate_chunks,
        chunk_count_by_type=chunk_count_by_type,
        avgdl=avgdl,
        idf=idf,
    )


def retrieve(
    query: str,
    doc_dict: dict,
    top_k: int = 6,
    include_captions: bool = True,
    include_tables: bool = True,
    include_neighbor_window: bool = True,
    max_neighbor_chunks: int = 4,
    retrieval_mode: str = "lexical",
    answer_mode: Optional[str] = None,
) -> list[RetrievalChunk]:
    """Retrieve top-k relevant chunks from a ParsedDocument dict."""
    chunks, _stats = _retrieve_with_metadata(
        query,
        doc_dict,
        top_k=top_k,
        include_captions=include_captions,
        include_tables=include_tables,
        include_neighbor_window=include_neighbor_window,
        max_neighbor_chunks=max_neighbor_chunks,
        retrieval_mode=retrieval_mode,
        answer_mode=answer_mode,
    )
    return chunks


# ---------------------------------------------------------------------------
# Persistence (T048)
# ---------------------------------------------------------------------------

def get_retrieval_dir(run_dir: pathlib.Path) -> pathlib.Path:
    return run_dir / "retrieval"


def get_retrieval_artifact_path(
    run_dir: pathlib.Path,
    pdf_id: str,
    column_name: str,
    row_id: Optional[str] = None,
) -> pathlib.Path:
    safe_col = _safe_filename(column_name)
    if row_id:
        safe_row = _safe_filename(row_id, max_len=24)
        return get_retrieval_dir(run_dir) / pdf_id / f"{safe_col}__{safe_row}.json"
    return get_retrieval_dir(run_dir) / pdf_id / f"{safe_col}.json"


def get_prepared_retrieval_index_path(
    run_dir: pathlib.Path,
    pdf_id: str,
    retrieval_mode: str,
    include_captions: bool = True,
    include_tables: bool = True,
) -> pathlib.Path:
    safe_pdf = _safe_filename(pdf_id, max_len=64)
    safe_mode = _safe_filename(retrieval_mode, max_len=32)
    captions = "cap1" if include_captions else "cap0"
    tables = "tbl1" if include_tables else "tbl0"
    return get_retrieval_dir(run_dir) / "_indexes" / f"{safe_pdf}__{safe_mode}__{captions}__{tables}__typedctx1.json"


def _run_relative_path(run_dir: pathlib.Path, path: pathlib.Path) -> str:
    try:
        return path.relative_to(run_dir).as_posix()
    except ValueError:
        return path.as_posix()


def persist_prepared_retrieval_index(
    run_dir: pathlib.Path,
    *,
    pdf_id: str,
    retrieval_mode: str,
    include_captions: bool,
    include_tables: bool,
    document_fingerprint: str,
    index: RetrievalPreparedIndex,
) -> pathlib.Path:
    path = get_prepared_retrieval_index_path(
        run_dir,
        pdf_id,
        retrieval_mode,
        include_captions=include_captions,
        include_tables=include_tables,
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(
        path,
        {
            "schema_version": PREPARED_RETRIEVAL_INDEX_SCHEMA_VERSION,
            "pdf_id": pdf_id,
            "retrieval_mode": retrieval_mode,
            "include_captions": include_captions,
            "include_tables": include_tables,
            "typed_scoring_context": CANONICAL_TYPED_SCORING_CONTEXT,
            "document_fingerprint": document_fingerprint,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "index": index.model_dump(),
        },
    )
    return path


def load_prepared_retrieval_index(
    run_dir: pathlib.Path,
    *,
    pdf_id: str,
    retrieval_mode: str,
    include_captions: bool,
    include_tables: bool,
    expected_document_fingerprint: str | None = None,
) -> RetrievalPreparedIndex | None:
    path = get_prepared_retrieval_index_path(
        run_dir,
        pdf_id,
        retrieval_mode,
        include_captions=include_captions,
        include_tables=include_tables,
    )
    if not path.exists():
        return None
    data = read_json(path)
    if data.get("schema_version") != PREPARED_RETRIEVAL_INDEX_SCHEMA_VERSION:
        raise ValueError("prepared retrieval index has an unknown schema_version")
    if data.get("pdf_id") != pdf_id:
        raise ValueError("prepared retrieval index pdf_id does not match request")
    if data.get("retrieval_mode") != retrieval_mode:
        raise ValueError("prepared retrieval index retrieval_mode does not match request")
    if bool(data.get("include_captions")) != include_captions:
        raise ValueError("prepared retrieval index caption policy does not match request")
    if bool(data.get("include_tables")) != include_tables:
        raise ValueError("prepared retrieval index table policy does not match request")
    if str(data.get("typed_scoring_context") or "none") != CANONICAL_TYPED_SCORING_CONTEXT:
        raise ValueError("prepared retrieval index typed scoring context does not match request")
    if (
        expected_document_fingerprint is not None
        and data.get("document_fingerprint") != expected_document_fingerprint
    ):
        raise ValueError("prepared retrieval index document_fingerprint does not match request")
    return RetrievalPreparedIndex.model_validate(data.get("index") or {})


def persist_retrieval_result(
    run_dir: pathlib.Path,
    result: RetrievalResult,
    *,
    row_id: Optional[str] = None,
) -> pathlib.Path:
    """Persist a retrieval result as JSON for inspection (T048)."""
    path = get_retrieval_artifact_path(run_dir, result.pdf_id, result.column_name, row_id=row_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_json(path, result.model_dump())
    return path


def load_retrieval_result(
    run_dir: pathlib.Path,
    pdf_id: str,
    column_name: str,
) -> Optional[RetrievalResult]:
    """Load a persisted retrieval result."""
    path = get_retrieval_artifact_path(run_dir, pdf_id, column_name)
    if not path.exists():
        return None
    try:
        data = read_json(path)
        return RetrievalResult.model_validate(data)
    except Exception:
        return None


def run_retrieval_for_cell(
    run_id: str,
    pdf_id: str,
    column_name: str,
    column_description: str,
    doc_dict: dict,
    run_dir: pathlib.Path,
    top_k: int = 6,
    max_neighbor_chunks: int = 4,
    mode: str = "baseline",
    rescue_reason: Optional[str] = None,
    retrieval_mode: str = "lexical",
    retrieval_cache: dict[tuple[str, str, bool, bool], RetrievalPreparedIndex] | None = None,
    cache_key: str | None = None,
    row_scope_context: Optional[dict[str, str]] = None,
    row_id: Optional[str] = None,
    field_type: Optional[str] = None,
    answer_mode: Optional[str] = None,
) -> RetrievalResult:
    """Build and persist retrieval result for one (pdf, column) pair."""
    normalized_answer_mode = _normalize_answer_mode(answer_mode)
    query, policy = _build_retrieval_query_with_policy(
        column_name,
        column_description,
        row_scope_context=row_scope_context,
    )
    prepared_index: RetrievalPreparedIndex | None = None
    include_captions = True
    include_tables = True
    include_neighbor_window = True
    allowed_chunk_types = ["abstract", "caption", "figure", "list_item", "paragraph", "section", "table_region"]
    document_fingerprint = _document_retrieval_fingerprint(doc_dict)
    persistent_index_path = get_prepared_retrieval_index_path(
        run_dir,
        pdf_id,
        retrieval_mode,
        include_captions=include_captions,
        include_tables=include_tables,
    )
    persistent_index_source: str | None = None
    persistent_index_build_ms = 0.0
    persistent_index_load_ms = 0.0
    persistent_index_load_error: str | None = None
    used_cached_index = False
    if retrieval_cache is not None and cache_key is not None:
        cache_tuple = (cache_key, retrieval_mode, include_captions, include_tables)
        prepared_index = retrieval_cache.get(cache_tuple)
        used_cached_index = prepared_index is not None
        if used_cached_index:
            persistent_index_source = "memory"

    if prepared_index is None:
        load_started = perf_counter()
        try:
            prepared_index = load_prepared_retrieval_index(
                run_dir,
                pdf_id=pdf_id,
                retrieval_mode=retrieval_mode,
                include_captions=include_captions,
                include_tables=include_tables,
                expected_document_fingerprint=document_fingerprint,
            )
        except Exception as exc:
            prepared_index = None
            persistent_index_load_error = str(exc)
        persistent_index_load_ms = (perf_counter() - load_started) * 1000.0
        if prepared_index is not None:
            used_cached_index = True
            persistent_index_source = "disk"
            if retrieval_cache is not None and cache_key is not None:
                retrieval_cache[cache_tuple] = prepared_index

    if prepared_index is None:
        build_started = perf_counter()
        prepared_index = prepare_retrieval_index(
            doc_dict,
            include_captions=include_captions,
            include_tables=include_tables,
        )
        persistent_index_build_ms = (perf_counter() - build_started) * 1000.0
        persist_prepared_retrieval_index(
            run_dir,
            pdf_id=pdf_id,
            retrieval_mode=retrieval_mode,
            include_captions=include_captions,
            include_tables=include_tables,
            document_fingerprint=document_fingerprint,
            index=prepared_index,
        )
        persistent_index_source = "built"
        if retrieval_cache is not None and cache_key is not None:
            retrieval_cache[cache_tuple] = prepared_index

    chunks, stats = _retrieve_with_metadata(
        query,
        doc_dict,
        top_k=top_k,
        include_captions=include_captions,
        include_tables=include_tables,
        include_neighbor_window=include_neighbor_window,
        max_neighbor_chunks=max_neighbor_chunks,
        retrieval_mode=retrieval_mode,
        prepared_index=prepared_index,
        used_cached_index=used_cached_index,
        field_type=field_type,
        answer_mode=normalized_answer_mode,
    )
    stats = stats.model_copy(
        update={
            "chunk_build_ms": round(float(stats.chunk_build_ms) + persistent_index_build_ms, 3),
            "total_ms": round(
                float(stats.total_ms) + persistent_index_build_ms + persistent_index_load_ms,
                3,
            ),
            "persistent_index_source": persistent_index_source,
            "persistent_index_path": _run_relative_path(run_dir, persistent_index_path),
            "persistent_index_schema_version": PREPARED_RETRIEVAL_INDEX_SCHEMA_VERSION,
            "persistent_index_build_ms": round(persistent_index_build_ms, 3),
            "persistent_index_load_ms": round(persistent_index_load_ms, 3),
            "persistent_index_load_error": persistent_index_load_error,
        }
    )
    scoring_profile = "bm25_plus_token_coverage" if retrieval_mode == "hybrid_experimental" else "bm25_lite"
    policy = policy.model_copy(
        update={
            "scoring_profile": scoring_profile,
            "allowed_chunk_types": allowed_chunk_types,
            "include_captions": include_captions,
            "include_tables": include_tables,
            "include_neighbor_window": include_neighbor_window,
            "max_neighbor_chunks": max_neighbor_chunks,
            "top_k": top_k,
            "typed_scoring_context": CANONICAL_TYPED_SCORING_CONTEXT,
            "rerank_profile": CANONICAL_RERANK_PROFILE,
            "answer_mode": normalized_answer_mode,
        }
    )
    result = RetrievalResult(
        run_id=run_id,
        pdf_id=pdf_id,
        column_name=column_name,
        query=query,
        top_k=top_k,
        chunks=chunks,
        mode=retrieval_mode,
        request_mode=mode,
        policy=policy.model_dump(),
        stats=stats.model_dump(),
        rescue_reason=rescue_reason,
        retrieved_at=datetime.now(timezone.utc).isoformat(),
    )
    persist_retrieval_result(run_dir, result, row_id=row_id if row_scope_context else None)
    return result
