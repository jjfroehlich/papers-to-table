# Architecture

This page explains how papers-to-table parses PDFs, finds relevant passages without neural embeddings, prompts local models, and anchors quotes to PDF highlights.

![Main-app extraction, review, and export lifecycle](../diagrams/refined_svg/02_main_app_lifecycle_refined.svg)

## System boundaries and local safeguards

Three independent tools share the repository: the **Main App** (`app/`, React UI + FastAPI), **Eval** (`tools/eval/`, gold-table scorer), and **Optimizer** (`tools/optimizer/`, benchmark runner). They communicate only through saved files and CLI calls. Browser and headless runs execute the same backend pipeline.

Browser sessions require a session token in the URL `#` fragment and allow LM Studio connections only on `localhost`. PDF parsing runs inside an isolated worker process with memory, time, and page caps so a corrupt file cannot crash the app. Source spreadsheets and PDFs are copied into `inputs/` and never modified in place.

## How information is found (no embeddings or vector database)

![Zero-embedding retrieval, prompt assembly, and PDF highlight anchoring](../diagrams/refined_svg/05_retrieval_and_anchoring_refined.svg)

Papers-to-table does not use neural embeddings or a vector database. In `retrieval.mode: "hybrid"` (default), passage search combines keyword scoring (BM25) with query-term coverage; `"lexical"` uses keyword scoring alone. For each cell, the app ranks passages in milliseconds and boosts chunks that fit the question (such as tables for numbers or captions for figures). It also adds neighboring text and a short paper header (title, authors, year, section outline, and abstract).

Skipping embeddings leaves all GPU memory for the extraction model and writes reproducible per-paper JSON indexes under `retrieval/_indexes/`. Across 30 benchmark PDFs (303 cells), keyword + coverage search reached higher `recall@12` (71.3%) than local neural-embedding fusion (67.7%), because scientific extraction depends on exact acronyms, units, counts, and table headers.

## Extraction pipeline stages

### 1. Parsing and row matching

Each PDF is parsed with Docling (plus optional OCR when `parser.ocr_enabled` is true) into ordered text blocks, figures, and paper metadata. Results are cached so unchanged PDFs are not parsed twice. Large tables are split into smaller chunks that keep their column headers, and page images render only when needed.

Parsed PDFs match to spreadsheet rows by DOI and title similarity (`matching.ambiguity_threshold`). Unmatched PDFs stage new rows in browser mode, and multi-row papers (`is_row_scope`) attach condition context to both search and prompts.

### 2. Cached paper headers and optional fallbacks

The app processes one paper at a time and puts the paper header at the start of every prompt. That way LM Studio can reuse the processed header across all columns of the same PDF instead of reading it again for each cell. Bibliographic columns fill from paper metadata without calling the model. Other fields request structured JSON at `temperature: 0.0` and return a value, status (`found`, `inferred`, or `unclear`), verbatim quotes, and a short rationale.

If the first text pass already finds a clear answer with a verbatim quote, extraction stops in one call. When evidence is weak or a column asks about a figure, the app can run a few capped follow-up steps: a wider search (`recall_rescue`), a quote check, a vision check on up to 2 figures, or a final tie-breaker call.

### 3. PDF highlight anchoring

Each returned quote is matched back to the PDF in three steps. An exact text match gives exact highlight coordinates. If line wraps or OCR break an exact match, word overlap highlights the approximate area. If neither matches, the app keeps the quote and page number without guessing a box. Proposals and quotes are saved to `proposals/proposals.jsonl` and `evidence/` for [Browser review](browser-review.md) and [export](outputs-and-artifacts.md).
