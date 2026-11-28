#!/usr/bin/env python3
"""Stage-0 offline chunk recall@k evaluation for Hybrid BM25 + Local Embedding RRF.

Loads cached DEV parsed documents (`benchmark_datasets/*/pdfs/.extract_structured_parse_cache/**/parsed_document.json`)
and canonical gold tables, then compares chunk `recall@12` across:
  (a) regex-free BM25 + lexical coverage
  (b) current BM25 + coverage + typed evidence-aware nudges
  (c) Hybrid BM25 + Local Embedding Reciprocal Rank Fusion (RRF: 1/(60 + r_bm25) + 1/(60 + r_embed))

Also inspects `GET <base_url>/api/v1/models` before and after embedding calls to verify
that local LLM residency is preserved (no unintended eviction when embedding models run).
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable
from urllib import request as urllib_request

REPO_ROOT = Path(__file__).resolve().parents[1]
BACKEND_SRC = REPO_ROOT / "app" / "backend" / "src"
if str(BACKEND_SRC) not in sys.path:
    sys.path.insert(0, str(BACKEND_SRC))

from backend.app.retrieval import (  # noqa: E402
    RetrievalChunk,
    _rerank_scored_chunks,
    _score_chunks_with_metadata,
    build_chunks_from_parsed_doc,
    build_retrieval_query,
)

DEV_DATASETS: tuple[str, ...] = (
    "covid19_ct_cohorts",
    "multi_experiment_claims",
    "materials_mechanical_alloys",
    "genome_editing_tools",
    "massively_parallel_reporter_assays",
)

DEFAULT_BASE_URL = "http://127.0.0.1:1234"
DEFAULT_EMBEDDING_MODEL = "text-embedding-bge-small-en-v1.5"
DEFAULT_TOP_K = 12
DEFAULT_RRF_K = 60

_NOT_FOUND_SENTINELS = frozenset({"not_found", "not found", "n/a", "na", "none", ""})
_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "from",
        "that",
        "this",
        "were",
        "was",
        "are",
        "not",
        "has",
        "have",
        "had",
        "but",
        "its",
        "into",
        "over",
        "than",
        "also",
        "between",
        "using",
        "used",
        "both",
        "each",
        "more",
        "less",
        "only",
    }
)


@dataclass(frozen=True)
class EvalCell:
    dataset: str
    row_id: str
    pdf_id: str
    column_name: str
    column_description: str
    field_type: str | None
    gold_value: str
    row_scope_context: dict[str, str]


def _normalize_text(text: str) -> str:
    return re.sub(r"\s+", " ", str(text or "").strip().lower())


def _significant_tokens(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", _normalize_text(text))
    return [tok for tok in tokens if (len(tok) >= 3 or tok.isdigit()) and tok not in _STOPWORDS]


def chunk_contains_gold(chunk_text: str, gold_value: str, field_type: str | None = None) -> bool:
    """Heuristic offline oracle checking whether *chunk_text* contains evidence for *gold_value*."""
    norm_gold = _normalize_text(gold_value)
    if not norm_gold or norm_gold in _NOT_FOUND_SENTINELS:
        return False
    norm_chunk = _normalize_text(chunk_text)
    if not norm_chunk:
        return False
    if norm_gold in norm_chunk:
        return True

    # For numeric values, also match the core number without trailing units/punctuation
    if field_type and str(field_type).strip().lower() in {"number", "numeric"}:
        nums = re.findall(r"[-+]?\d+(?:,\d{3})*(?:\.\d+)?", norm_gold)
        if nums:
            chunk_no_commas = norm_chunk.replace(",", "")
            for num in nums:
                clean_num = num.replace(",", "")
                if re.search(rf"(?<![0-9.]){re.escape(clean_num)}(?![0-9.])", chunk_no_commas):
                    return True

    # For multi-word / prose / multi-value fields, check significant token overlap
    gold_tokens = _significant_tokens(norm_gold)
    if not gold_tokens:
        return False
    chunk_tokens = set(_significant_tokens(norm_chunk))
    if not chunk_tokens:
        return False
    matched = sum(1 for tok in set(gold_tokens) if tok in chunk_tokens)
    unique_count = len(set(gold_tokens))
    threshold = 1.0 if unique_count <= 2 else 0.6
    return (matched / unique_count) >= threshold


def discover_parsed_documents(benchmark_root: Path) -> dict[str, Path]:
    """Index cached `parsed_document.json` files by PDF stem (exact, lowercase, and diagnostics pdf_path stem)."""
    index: dict[str, Path] = {}
    for cache_dir in sorted(benchmark_root.glob("*/pdfs/.extract_structured_parse_cache")):
        # Standard nested layout: <hash>/parsed/<pdf_id>/parsed_document.json
        for parsed_path in sorted(cache_dir.glob("*/parsed/*/parsed_document.json")):
            pdf_id = parsed_path.parent.name
            index[pdf_id] = parsed_path
            index[pdf_id.lower()] = parsed_path
            diag_path = parsed_path.parent / "diagnostics.json"
            if diag_path.exists():
                try:
                    diag = json.loads(diag_path.read_text(encoding="utf-8"))
                    raw_pdf_path = str(diag.get("pdf_path") or "").strip()
                    if raw_pdf_path:
                        stem = Path(raw_pdf_path.replace("\\", "/")).stem
                        if stem:
                            index[stem] = parsed_path
                            index[stem.lower()] = parsed_path
                except Exception:
                    pass
        # Flat fallback layout for synthetic test caches: <pdf_id>.json
        for flat_path in sorted(cache_dir.glob("*.json")):
            stem = flat_path.stem
            if stem not in index:
                index[stem] = flat_path
                index[stem.lower()] = flat_path
    return index


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _load_schema_map(schema_path: Path) -> dict[str, dict[str, str]]:
    rows = _read_csv_rows(schema_path)
    out: dict[str, dict[str, str]] = {}
    for row in rows:
        name = str(row.get("column_name") or "").strip()
        if name:
            out[name] = {
                "description": str(row.get("description") or "").strip(),
                "field_type": str(row.get("field_type") or "").strip() or "",
            }
    return out


def _detect_target_columns(template_rows: list[dict[str, str]], schema_map: dict[str, dict[str, str]]) -> list[str]:
    if not template_rows:
        return list(schema_map.keys())
    headers = list(template_rows[0].keys())
    targets: list[str] = []
    for col in headers:
        if col in schema_map and all(not str(r.get(col) or "").strip() for r in template_rows):
            targets.append(col)
    return targets


def _match_row_to_pdf_id(
    row: dict[str, str],
    dataset_pdf_ids: list[str],
    pdf_front_text: dict[str, str],
) -> str | None:
    explicit = str(row.get("pdf_id") or "").strip()
    if explicit:
        return explicit
    doi = _normalize_text(row.get("DOI") or row.get("doi") or "")
    if doi and len(doi) >= 6:
        for pid in dataset_pdf_ids:
            if doi in pdf_front_text.get(pid, ""):
                return pid
    title = _normalize_text(row.get("Title") or row.get("title") or "")
    if title:
        title_tokens = set(_significant_tokens(title))
        best_pid: str | None = None
        best_score = 0.0
        for pid in dataset_pdf_ids:
            front = pdf_front_text.get(pid, "")
            if not front:
                continue
            if title[:60] in front:
                return pid
            if title_tokens:
                front_tokens = set(_significant_tokens(front))
                overlap = len(title_tokens & front_tokens) / len(title_tokens)
                if overlap > best_score:
                    best_score = overlap
                    best_pid = pid
        if best_pid is not None and best_score >= 0.4:
            return best_pid
    return None


def _detect_scope_columns(
    template_rows: list[dict[str, str]],
    target_columns: set[str],
    row_pdf_ids: list[str | None],
) -> list[str]:
    if not template_rows:
        return []
    pdf_counts: dict[str, int] = {}
    for pid in row_pdf_ids:
        if pid:
            pdf_counts[pid] = pdf_counts.get(pid, 0) + 1
    if not any(count > 1 for count in pdf_counts.values()):
        return []
    skip = {"row_id", "row_index", "pdf_id", "title", "authors", "publication year", "year", "doi", "journal"} | target_columns
    scope_cols: list[str] = []
    for col in template_rows[0].keys():
        if col in skip or col.lower() in skip:
            continue
        if any(str(r.get(col) or "").strip() for r in template_rows):
            scope_cols.append(col)
    return scope_cols


def load_dataset_cells(
    benchmark_root: Path,
    dataset_name: str,
    parsed_index: dict[str, Path] | None = None,
) -> list[EvalCell]:
    ds_dir = benchmark_root / dataset_name
    template_rows = _read_csv_rows(ds_dir / "table_template.csv")
    gold_rows = _read_csv_rows(ds_dir / "table_gold.csv")
    schema_map = _load_schema_map(ds_dir / "schema.csv")
    target_columns = _detect_target_columns(template_rows, schema_map)

    if parsed_index is None:
        parsed_index = discover_parsed_documents(benchmark_root)

    pdf_dir = ds_dir / "pdfs"
    dataset_pdf_ids = sorted(p.stem for p in pdf_dir.glob("*.pdf")) if pdf_dir.exists() else []
    pdf_front_text: dict[str, str] = {}
    for pid in dataset_pdf_ids:
        ppath = parsed_index.get(pid) or parsed_index.get(pid.lower())
        if ppath is None:
            continue
        try:
            doc = json.loads(ppath.read_text(encoding="utf-8"))
            front_parts = [str(b.get("text") or "") for b in (doc.get("blocks") or [])[:40] if isinstance(b, dict)]
            pdf_front_text[pid] = _normalize_text(" ".join(front_parts)[:6000])
        except Exception:
            continue

    template_by_row = {str(r.get("row_id") or i): r for i, r in enumerate(template_rows)}
    row_pdf_ids: list[str | None] = []
    for idx, gold_row in enumerate(gold_rows):
        row_id = str(gold_row.get("row_id") or idx)
        tmpl_row = template_by_row.get(row_id, {})
        merged_row = {**gold_row, **{k: v for k, v in tmpl_row.items() if str(v or "").strip()}}
        row_pdf_ids.append(_match_row_to_pdf_id(merged_row, dataset_pdf_ids, pdf_front_text))

    scope_columns = _detect_scope_columns(template_rows, set(target_columns), row_pdf_ids)

    cells: list[EvalCell] = []
    for idx, gold_row in enumerate(gold_rows):
        row_id = str(gold_row.get("row_id") or idx)
        tmpl_row = template_by_row.get(row_id, {})
        pdf_id = row_pdf_ids[idx]
        if not pdf_id:
            continue
        row_scope = {
            col: str(tmpl_row.get(col) or gold_row.get(col) or "").strip()
            for col in scope_columns
            if str(tmpl_row.get(col) or gold_row.get(col) or "").strip()
        }
        for col in target_columns:
            gold_val = str(gold_row.get(col) or "").strip()
            if not gold_val or _normalize_text(gold_val) in _NOT_FOUND_SENTINELS:
                continue
            if _normalize_text(gold_val) in {"yes", "no", "true", "false", "not_addressed"}:
                continue
            meta = schema_map.get(col, {})
            cells.append(
                EvalCell(
                    dataset=dataset_name,
                    row_id=row_id,
                    pdf_id=pdf_id,
                    column_name=col,
                    column_description=meta.get("description", ""),
                    field_type=meta.get("field_type") or None,
                    gold_value=gold_val,
                    row_scope_context=row_scope,
                )
            )
    return cells


def fetch_lm_studio_models(base_url: str, *, timeout: float = 30.0) -> dict[str, Any]:
    url = base_url.rstrip("/") + "/api/v1/models"
    req = urllib_request.Request(url, method="GET")
    with urllib_request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_lm_studio_embeddings(
    base_url: str,
    model_id: str,
    texts: list[str],
    *,
    timeout: float = 120.0,
    batch_size: int = 32,
) -> list[list[float]]:
    if not texts:
        return []
    url = base_url.rstrip("/") + "/v1/embeddings"
    vectors: list[list[float]] = []
    for start in range(0, len(texts), batch_size):
        batch = texts[start : start + batch_size]
        payload = json.dumps({"model": model_id, "input": batch}).encode("utf-8")
        req = urllib_request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib_request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        items = sorted(data.get("data") or [], key=lambda item: int(item.get("index", 0)))
        for item in items:
            vectors.append([float(v) for v in (item.get("embedding") or [])])
    return vectors


def extract_loaded_models_summary(models_payload: dict[str, Any]) -> dict[str, list[str]]:
    loaded_llms: list[str] = []
    loaded_embeddings: list[str] = []
    for entry in models_payload.get("models") or []:
        if not isinstance(entry, dict):
            continue
        instances = entry.get("loaded_instances") or []
        if not instances:
            continue
        key = str(entry.get("key") or "")
        model_type = str(entry.get("type") or "").strip().lower()
        is_embedding = model_type == "embedding" or "embed" in key.lower()
        if is_embedding:
            loaded_embeddings.append(key)
        else:
            loaded_llms.append(key)
    return {
        "loaded_llms": sorted(set(loaded_llms)),
        "loaded_embeddings": sorted(set(loaded_embeddings)),
    }


def cosine_similarity(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    norm_a = math.sqrt(sum(x * x for x in a))
    norm_b = math.sqrt(sum(y * y for y in b))
    if norm_a == 0.0 or norm_b == 0.0:
        return 0.0
    return dot / (norm_a * norm_b)


def rrf_fuse_chunks(
    bm25_ranked: list[tuple[float, RetrievalChunk]],
    embed_ranked: list[tuple[float, RetrievalChunk]],
    *,
    rrf_k: int = DEFAULT_RRF_K,
) -> list[tuple[float, RetrievalChunk]]:
    """Reciprocal Rank Fusion: 1/(rrf_k + r_bm25) + 1/(rrf_k + r_embed)."""
    bm25_rank: dict[str, int] = {}
    chunk_by_id: dict[str, RetrievalChunk] = {}
    for rank, (_score, chunk) in enumerate(bm25_ranked, start=1):
        bm25_rank[chunk.chunk_id] = rank
        chunk_by_id[chunk.chunk_id] = chunk

    embed_rank: dict[str, int] = {}
    for rank, (_score, chunk) in enumerate(embed_ranked, start=1):
        embed_rank[chunk.chunk_id] = rank
        chunk_by_id[chunk.chunk_id] = chunk

    fused: list[tuple[float, RetrievalChunk]] = []
    default_rank = len(chunk_by_id) + 1
    for cid, chunk in chunk_by_id.items():
        r_b = bm25_rank.get(cid, default_rank)
        r_e = embed_rank.get(cid, default_rank)
        score = (1.0 / (rrf_k + r_b)) + (1.0 / (rrf_k + r_e))
        fused.append((score, chunk))
    fused.sort(key=lambda item: -item[0])
    return fused


def evaluate_stage0(
    *,
    benchmark_root: Path = REPO_ROOT / "benchmark_datasets",
    datasets: tuple[str, ...] = DEV_DATASETS,
    base_url: str = DEFAULT_BASE_URL,
    embedding_model: str = DEFAULT_EMBEDDING_MODEL,
    top_k: int = DEFAULT_TOP_K,
    rrf_k: int = DEFAULT_RRF_K,
    skip_embeddings: bool = False,
    fetch_models_fn: Callable[[str], dict[str, Any]] = fetch_lm_studio_models,
    fetch_embeddings_fn: Callable[[str, str, list[str]], list[list[float]]] = fetch_lm_studio_embeddings,
) -> dict[str, Any]:
    parsed_index = discover_parsed_documents(benchmark_root)
    chunks_by_pdf: dict[str, list[RetrievalChunk]] = {}
    chunk_embeddings_by_pdf: dict[str, list[list[float]]] = {}

    residency_before: dict[str, list[str]] | None = None
    residency_after: dict[str, list[str]] | None = None
    if not skip_embeddings:
        try:
            residency_before = extract_loaded_models_summary(fetch_models_fn(base_url))
        except Exception as exc:
            residency_before = {"error": [str(exc)], "loaded_llms": [], "loaded_embeddings": []}

    dataset_reports: dict[str, dict[str, Any]] = {}
    totals = {
        "evaluated_cells": 0,
        "skipped_missing_cache": 0,
        "hits_bm25_coverage": 0,
        "hits_bm25_typed_nudges": 0,
        "hits_hybrid_rrf": 0,
    }
    embed_seconds = 0.0
    pdfs_evaluated: set[str] = set()

    for ds_name in datasets:
        cells = load_dataset_cells(benchmark_root, ds_name, parsed_index=parsed_index)
        ds_stats = {
            "evaluated_cells": 0,
            "skipped_missing_cache": 0,
            "hits_bm25_coverage": 0,
            "hits_bm25_typed_nudges": 0,
            "hits_hybrid_rrf": 0,
        }
        for cell in cells:
            parsed_path = parsed_index.get(cell.pdf_id) or parsed_index.get(cell.pdf_id.lower())
            if parsed_path is None:
                ds_stats["skipped_missing_cache"] += 1
                totals["skipped_missing_cache"] += 1
                continue
            if cell.pdf_id not in chunks_by_pdf:
                doc_dict = json.loads(parsed_path.read_text(encoding="utf-8"))
                chunks_by_pdf[cell.pdf_id] = build_chunks_from_parsed_doc(doc_dict)
            chunks = chunks_by_pdf[cell.pdf_id]
            if not chunks:
                continue
            pdfs_evaluated.add(cell.pdf_id)

            query = build_retrieval_query(
                cell.column_name,
                cell.column_description,
                row_scope_context=cell.row_scope_context or None,
            )

            # (a) Regex-free BM25 + coverage
            bm25_scored, _ = _score_chunks_with_metadata(query, chunks, retrieval_mode="hybrid")
            top_a = [chunk for _, chunk in bm25_scored[:top_k]]
            hit_a = any(chunk_contains_gold(c.display_text, cell.gold_value, cell.field_type) for c in top_a)

            # (b) Current BM25 + typed evidence-aware nudges
            nudged_scored, _ = _rerank_scored_chunks(
                query,
                bm25_scored,
                top_k=top_k,
                field_type=cell.field_type,
            )
            top_b = [chunk for _, chunk in nudged_scored[:top_k]]
            hit_b = any(chunk_contains_gold(c.display_text, cell.gold_value, cell.field_type) for c in top_b)

            # (c) Hybrid BM25 + Local Embedding RRF
            hit_c = False
            if not skip_embeddings:
                t0 = time.perf_counter()
                if cell.pdf_id not in chunk_embeddings_by_pdf:
                    chunk_texts = [c.retrieval_text for c in chunks]
                    chunk_embeddings_by_pdf[cell.pdf_id] = fetch_embeddings_fn(
                        base_url, embedding_model, chunk_texts
                    )
                query_vec = fetch_embeddings_fn(base_url, embedding_model, [query])[0]
                embed_seconds += time.perf_counter() - t0
                chunk_vecs = chunk_embeddings_by_pdf[cell.pdf_id]
                embed_scored = sorted(
                    [(cosine_similarity(query_vec, vec), chunk) for vec, chunk in zip(chunk_vecs, chunks)],
                    key=lambda item: -item[0],
                )
                fused = rrf_fuse_chunks(bm25_scored, embed_scored, rrf_k=rrf_k)
                top_c = [chunk for _, chunk in fused[:top_k]]
                hit_c = any(chunk_contains_gold(c.display_text, cell.gold_value, cell.field_type) for c in top_c)

            ds_stats["evaluated_cells"] += 1
            totals["evaluated_cells"] += 1
            if hit_a:
                ds_stats["hits_bm25_coverage"] += 1
                totals["hits_bm25_coverage"] += 1
            if hit_b:
                ds_stats["hits_bm25_typed_nudges"] += 1
                totals["hits_bm25_typed_nudges"] += 1
            if hit_c:
                ds_stats["hits_hybrid_rrf"] += 1
                totals["hits_hybrid_rrf"] += 1

        denom = ds_stats["evaluated_cells"]
        dataset_reports[ds_name] = {
            **ds_stats,
            f"recall@{top_k}_bm25_coverage": round(ds_stats["hits_bm25_coverage"] / denom, 4) if denom else None,
            f"recall@{top_k}_bm25_typed_nudges": round(ds_stats["hits_bm25_typed_nudges"] / denom, 4) if denom else None,
            f"recall@{top_k}_hybrid_rrf": (
                round(ds_stats["hits_hybrid_rrf"] / denom, 4) if (denom and not skip_embeddings) else None
            ),
        }

    if not skip_embeddings:
        try:
            residency_after = extract_loaded_models_summary(fetch_models_fn(base_url))
        except Exception as exc:
            residency_after = {"error": [str(exc)], "loaded_llms": [], "loaded_embeddings": []}

    llms_before = set((residency_before or {}).get("loaded_llms", []))
    llms_after = set((residency_after or {}).get("loaded_llms", []))
    evicted_llms = sorted(llms_before - llms_after)

    denom_total = totals["evaluated_cells"]
    rec_a = round(totals["hits_bm25_coverage"] / denom_total, 4) if denom_total else None
    rec_b = round(totals["hits_bm25_typed_nudges"] / denom_total, 4) if denom_total else None
    rec_c = round(totals["hits_hybrid_rrf"] / denom_total, 4) if (denom_total and not skip_embeddings) else None

    return {
        "top_k": top_k,
        "rrf_k": rrf_k,
        "embedding_model": None if skip_embeddings else embedding_model,
        "datasets": list(datasets),
        "pdfs_evaluated_count": len(pdfs_evaluated),
        "totals": {
            **totals,
            f"recall@{top_k}_bm25_coverage": rec_a,
            f"recall@{top_k}_bm25_typed_nudges": rec_b,
            f"recall@{top_k}_hybrid_rrf": rec_c,
            "delta_rrf_vs_bm25_coverage": round(rec_c - rec_a, 4) if (rec_c is not None and rec_a is not None) else None,
            "delta_rrf_vs_typed_nudges": round(rec_c - rec_b, 4) if (rec_c is not None and rec_b is not None) else None,
        },
        "embedding_elapsed_seconds": round(embed_seconds, 3),
        "residency_check": {
            "before": residency_before,
            "after": residency_after,
            "evicted_llms": evicted_llms,
            "llm_residency_preserved": len(evicted_llms) == 0,
        },
        "per_dataset": dataset_reports,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage-0 offline chunk recall@k screen for Hybrid BM25 + Embedding RRF.")
    parser.add_argument("--benchmark-root", type=Path, default=REPO_ROOT / "benchmark_datasets")
    parser.add_argument("--datasets", nargs="+", default=list(DEV_DATASETS))
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--embedding-model", default=DEFAULT_EMBEDDING_MODEL)
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--rrf-k", type=int, default=DEFAULT_RRF_K)
    parser.add_argument("--skip-embeddings", action="store_true", help="Run only offline BM25 baselines without hitting LM Studio.")
    parser.add_argument("--out", type=Path, default=None, help="Optional JSON output path.")
    args = parser.parse_args(argv)

    report = evaluate_stage0(
        benchmark_root=args.benchmark_root,
        datasets=tuple(args.datasets),
        base_url=args.base_url,
        embedding_model=args.embedding_model,
        top_k=args.top_k,
        rrf_k=args.rrf_k,
        skip_embeddings=args.skip_embeddings,
    )
    rendered = json.dumps(report, indent=2)
    if args.out is not None:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
