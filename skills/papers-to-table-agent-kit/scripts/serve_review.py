#!/usr/bin/env python3
from __future__ import annotations

import argparse
import secrets
import os
import ipaddress
import tempfile
import shutil
from path_policy import validate_tree, contained, verify_resources, atomic_write, no_links, publish, digest
import json
import mimetypes
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from apply_review_decisions import apply_decisions, write_latest_decisions  # noqa: E402
from review_package_common import (  # noqa: E402
    DECISIONS,
    decisions_path,
    evidence_path,
    latest_decisions,
    proposals_path,
    read_json,
    read_jsonl,
    resolve_input_path,
    review_index_path,
    review_package_path,
    reviewed_table_name,
    stable_id,
    utc_now,
)


def _json_bytes(payload: Any) -> bytes:
    return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")


def _safe_path(root: Path, request_path: str) -> Path | None:
    parsed = urlparse(request_path)
    rel = unquote(parsed.path.lstrip("/"))
    if not rel:
        rel = "human_review/index.html"
    if rel in {"review", "human_review"}:
        rel = "human_review/index.html"
    candidate = (root / rel).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def _canonical_review_path(path: str) -> str | None:
    parsed = urlparse(path)
    if parsed.path in {"", "/", "/review", "/review/", "/human_review"}:
        return "/human_review/index.html"
    return None


def _content_type_for_path(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix in {".js", ".mjs"}:
        return "text/javascript; charset=utf-8"
    if suffix == ".css":
        return "text/css; charset=utf-8"
    if suffix == ".svg":
        return "image/svg+xml"
    if suffix == ".pdf":
        return "application/pdf"
    return mimetypes.guess_type(str(path))[0] or "application/octet-stream"


def _cache_control_for_path(path: Path) -> str:
    if path.suffix.lower() in {".json", ".html", ".js", ".mjs", ".css", ".svg"}:
        return "no-store"
    return "public, max-age=60"


def _review_package(run_dir: Path) -> dict[str, Any]:
    payload = read_json(review_package_path(run_dir))
    if not isinstance(payload, dict):
        raise ValueError("human_review/review_package.json must contain an object.")
    return payload


def _text_value(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _row_title(row: dict[str, Any] | None, pdf: dict[str, Any] | None) -> str | None:
    values = row.get("values") if isinstance(row, dict) and isinstance(row.get("values"), dict) else {}
    for key in ("Title", "title", "paper_title", "Paper", "paper"):
        value = _text_value(values.get(key))
        if value:
            return value
    return _text_value(pdf.get("title") if pdf else None) or _text_value(row.get("paper_label") if row else None)


def _row_authors(row: dict[str, Any] | None, pdf: dict[str, Any] | None) -> str | None:
    values = row.get("values") if isinstance(row, dict) and isinstance(row.get("values"), dict) else {}
    authors = values.get("Authors") or values.get("authors") or (pdf.get("authors") if pdf else None)
    if isinstance(authors, list):
        return "; ".join(str(item) for item in authors if _text_value(item))
    return _text_value(authors)


def _row_year(row: dict[str, Any] | None, pdf: dict[str, Any] | None) -> str | int | None:
    values = row.get("values") if isinstance(row, dict) and isinstance(row.get("values"), dict) else {}
    return _text_value(values.get("Publication Year")) or _text_value(values.get("year")) or (pdf.get("year") if pdf else None)


def _package_maps(package: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    rows = {
        str(row.get("row_id")): row
        for row in package.get("rows", [])
        if isinstance(row, dict) and row.get("row_id")
    }
    pdfs = {
        str(pdf.get("pdf_id")): pdf
        for pdf in package.get("pdfs", [])
        if isinstance(pdf, dict) and pdf.get("pdf_id")
    }
    columns = {
        str(column.get("column_name")): column
        for column in package.get("columns", [])
        if isinstance(column, dict) and column.get("column_name")
    }
    return rows, pdfs, columns


def _evidence_by_proposal(run_dir: Path) -> dict[str, list[dict[str, Any]]]:
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in read_jsonl(evidence_path(run_dir)):
        row = dict(row)
        if not row.get("quote_text"):
            row["quote_text"] = row.get("table_text") or row.get("evidence_text") or row.get("caption_text")
        grouped.setdefault(str(row.get("proposal_id") or ""), []).append(row)
    for rows in grouped.values():
        rows.sort(key=lambda item: int(item.get("evidence_rank") or 9999))
    return grouped


def _enriched_proposals(run_dir: Path) -> list[dict[str, Any]]:
    package = _review_package(run_dir)
    rows, pdfs, _columns = _package_maps(package)
    latest = latest_decisions(read_jsonl(decisions_path(run_dir)))
    proposals: list[dict[str, Any]] = []
    for proposal in read_jsonl(proposals_path(run_dir)):
        item = dict(proposal)
        row = rows.get(str(item.get("row_id") or ""))
        pdf = pdfs.get(str(item.get("pdf_id") or ""))
        item["latest_decision"] = latest.get(str(item.get("proposal_id") or ""))
        item.setdefault("paper_title", _row_title(row, pdf))
        item.setdefault("paper_authors", _row_authors(row, pdf))
        item.setdefault("paper_year", _row_year(row, pdf))
        item.setdefault("is_figure_derived", False)
        item.setdefault("is_fallback_evidence", False)
        proposals.append(item)
    return proposals


def _proposal_detail(run_dir: Path, proposal_id: str) -> dict[str, Any]:
    package = _review_package(run_dir)
    rows, _pdfs, columns = _package_maps(package)
    decisions = read_jsonl(decisions_path(run_dir))
    decision_history = [row for row in decisions if str(row.get("proposal_id") or "") == proposal_id]
    latest = latest_decisions(decisions).get(proposal_id)
    evidence = _evidence_by_proposal(run_dir).get(proposal_id, [])
    for proposal in _enriched_proposals(run_dir):
        if str(proposal.get("proposal_id") or "") != proposal_id:
            continue
        proposal["latest_decision"] = latest
        return {
            "proposal": proposal,
            "evidence": evidence,
            "latest_decision": latest,
            "decision_history": decision_history,
            "row_context": rows.get(str(proposal.get("row_id") or ""), {}).get("values", {}),
            "column_definition": columns.get(str(proposal.get("column_name") or "")),
        }
    raise KeyError(f"Unknown proposal_id: {proposal_id}")


def _review_progress(run_dir: Path) -> dict[str, Any]:
    proposals = [item for item in _enriched_proposals(run_dir) if item.get("review_bucket") != "diagnostic"]
    counts = {"accepted": 0, "accepted_with_edit": 0, "confirmed_no_data": 0, "rejected": 0}
    for proposal in proposals:
        decision = (proposal.get("latest_decision") or {}).get("decision")
        if decision in counts:
            counts[decision] += 1
    reviewed = sum(counts.values())
    return {
        "run_id": proposals[0].get("run_id") if proposals else _review_package(run_dir).get("run_id", run_dir.name),
        "total_proposals": len(proposals),
        "reviewed": reviewed,
        "pending": max(len(proposals) - reviewed, 0),
        **counts,
    }


def _review_table(run_dir: Path) -> dict[str, Any]:
    package = _review_package(run_dir)
    proposals = _enriched_proposals(run_dir)
    proposals_by_cell = {
        (str(proposal.get("row_id") or ""), str(proposal.get("column_name") or "")): proposal
        for proposal in proposals
    }
    columns = [
        {
            "name": str(column.get("column_name") or ""),
            "description": column.get("description"),
            "field_type": column.get("field_type"),
            "is_target": bool(column.get("is_target", True)),
        }
        for column in package.get("columns", [])
        if isinstance(column, dict) and column.get("column_name")
    ]
    out_rows = []
    for row in package.get("rows", []):
        if not isinstance(row, dict):
            continue
        values = row.get("values") if isinstance(row.get("values"), dict) else {}
        cells: dict[str, Any] = {}
        for column in columns:
            column_name = column["name"]
            proposal = proposals_by_cell.get((str(row.get("row_id") or ""), column_name))
            original_value = values.get(column_name)
            decision = (proposal.get("latest_decision") or {}).get("decision") if proposal else None
            display_status = decision or ("pending" if proposal else "unchanged")
            if decision == "accepted":
                display_value = proposal.get("proposed_value")
            elif decision == "accepted_with_edit":
                display_value = (proposal.get("latest_decision") or {}).get("edited_value") or proposal.get("proposed_value")
            elif decision in {"confirmed_no_data", "rejected"}:
                display_value = original_value
            elif proposal:
                display_value = proposal.get("proposed_value") or original_value
            else:
                display_value = original_value
            cells[column_name] = {
                "column_name": column_name,
                "original_value": original_value,
                "display_value": display_value,
                "display_status": display_status,
                "has_proposal": proposal is not None,
                "proposal": proposal,
            }
        out_rows.append(
            {
                "row_id": row.get("row_id"),
                "row_index": row.get("row_index"),
                "paper_label": row.get("paper_label") or row.get("row_id"),
                "title": _row_title(row, None),
                "values": values,
                "cells": cells,
            }
        )
    return {"run_id": package.get("run_id", run_dir.name), "columns": columns, "rows": out_rows, "proposal_count": len(proposals)}


def make_handler(run_dir: Path):
    class ReviewHandler(BaseHTTPRequestHandler):
        server_version = "papers-to-table-agent-kit/1.0"

        def log_message(self, format: str, *args: Any) -> None:
            if getattr(self.server, "quiet", False):
                return
            super().log_message(format, *args)

        def _send_json(self, status: int, payload: Any) -> None:
            if self.command == "POST" and status < 400 and self.path != "/api/session/refresh":
                source = decisions_path(run_dir)
                if source.is_file():
                    atomic_write(decisions_path(self.server.original_run), source.read_bytes())
                    self.server.decision_revision = digest(decisions_path(self.server.original_run))
            body = _json_bytes(payload)
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Decision-Revision", self.server.content_digest + ":" + (self.server.decision_revision or "initial"))
            self.end_headers()
            self.wfile.write(body)

        def _send_text(self, status: int, message: str) -> None:
            body = message.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_redirect(self, location: str) -> None:
            body = f"Redirecting to {location}\n".encode("utf-8")
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Decision-Revision", self.server.content_digest + ":" + (self.server.decision_revision or "initial"))
            self.end_headers()
            self.wfile.write(body)

        def _send_file(self, path: Path, content_type=None, download=False) -> None:
            content_type = content_type or _content_type_for_path(path)
            body = no_links(path).read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            if download:
                from urllib.parse import quote
                self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + quote(path.name))
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", _cache_control_for_path(path))
            self.end_headers()
            self.wfile.write(body)

        def _authorized(self, privileged=True):
            origin = self.headers.get("Origin")
            host = self.headers.get("Host", "")
            expected = self.server.session_host
            try: peer_ok = ipaddress.ip_address(self.client_address[0]).is_loopback
            except ValueError: peer_ok = False
            if not peer_ok or host != expected or (origin is not None and origin != "http://" + expected) or any(self.headers.get(h) for h in ("Forwarded", "X-Forwarded-For", "X-Forwarded-Host")):
                self._send_text(403, "Local origin required")
                return False
            if privileged and not secrets.compare_digest(self.headers.get("Authorization", "").encode("utf-8"), ("Bearer " + self.server.session_token).encode("utf-8")):
                self._send_text(401, "Local session required")
                return False
            return True

        def end_headers(self):
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            super().end_headers()

        def do_GET(self) -> None:
            if not self._authorized(self.path.startswith("/api/")): return
            parsed = urlparse(self.path)
            try:
                canonical_review_path = _canonical_review_path(self.path)
                if canonical_review_path:
                    self._send_redirect(canonical_review_path)
                    return
                if parsed.path == '/api/export-preview':
                    table = _review_table(run_dir)
                    changes = []
                    preserved = 0
                    for row in table['rows']:
                        for name, cell in row['cells'].items():
                            decision = ((cell.get('proposal') or {}).get('latest_decision') or {}).get('decision')
                            if decision in {'accepted', 'accepted_with_edit'}:
                                changes.append({'row_id': row['row_id'], 'column_name': name, 'before': cell.get('original_value'), 'after': cell.get('display_value')})
                            elif str(cell.get('original_value') or '').strip(): preserved += 1
                    self._send_json(200, {'changes': changes, 'counts': _review_progress(run_dir), 'preserved_values': preserved,
                        'destination': str(self.server.export_dir), 'warnings': [], 'fidelity': 'Reviewed CSV with audit artifacts.'})
                    return
                if parsed.path == "/api/export-target":
                    package = _review_package(run_dir)
                    target = self.server.export_dir / reviewed_table_name(run_dir, package.get("source", {}))
                    self._send_json(200, {"path":str(target), "sha256":digest(target) if target.is_file() else None})
                    return
                if parsed.path.startswith("/api/downloads/"):
                    entry = self.server.downloads.get(parsed.path.removeprefix("/api/downloads/"))
                    if entry is None: self._send_text(404, "Unknown download"); return
                    path, media = entry
                    self._send_file(path, media, download=True)
                    return
                if parsed.path == "/api/package":
                    self._send_json(200, _review_package(run_dir))
                    return
                if parsed.path == "/api/decisions":
                    self._send_json(200, {"decisions": read_jsonl(decisions_path(run_dir))})
                    return
                if parsed.path == "/api/proposals":
                    proposals = _enriched_proposals(run_dir)
                    query = parse_qs(parsed.query)
                    if (query.get("reviewable_only") or [""])[0].lower() in {"1", "true", "yes"}:
                        proposals = [proposal for proposal in proposals if proposal.get("review_bucket") != "diagnostic"]
                    self._send_json(200, {"run_id": _review_package(run_dir).get("run_id", run_dir.name), "count": len(proposals), "proposals": proposals})
                    return
                if parsed.path.startswith("/api/proposals/"):
                    proposal_id = unquote(parsed.path.removeprefix("/api/proposals/"))
                    self._send_json(200, _proposal_detail(run_dir, proposal_id))
                    return
                if parsed.path == "/api/review-table":
                    self._send_json(200, _review_table(run_dir))
                    return
                if parsed.path == "/api/progress-review":
                    self._send_json(200, _review_progress(run_dir))
                    return
                if parsed.path.startswith("/api/assets/pdf/"):
                    pdf_id = unquote(parsed.path.removeprefix("/api/assets/pdf/"))
                    package = _review_package(run_dir)
                    pdf = next((item for item in package.get("pdfs", []) if isinstance(item, dict) and str(item.get("pdf_id")) == pdf_id), None)
                    if not pdf:
                        self._send_text(404, f"Unknown pdf_id: {pdf_id}")
                        return
                    path_value = str(pdf.get("path") or "").strip()
                    candidate = resolve_input_path(run_dir, path_value)
                    if not candidate.exists() or not candidate.is_file():
                        self._send_text(404, f"PDF not found: {pdf_id}")
                        return
                    self._send_file(candidate, "application/pdf")
                    return
            except KeyError as exc:
                self._send_json(404, {"ok": False, "error": str(exc)})
                return
            except Exception as exc:
                self._send_json(500, {"ok": False, "error": str(exc)})
                return
            # Only installed assets are executable. No generic run-directory serving.
            installed = SCRIPT_DIR.parent / "assets/review_app"
            if parsed.path == "/human_review/index.html":
                html = (installed / "index.html").read_text(encoding="utf-8")
                html = html.replace("__REVIEW_PACKAGE_JSON__", "null").replace("__REVIEW_MODE_JSON__", '"served"')
                body = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Decision-Revision", self.server.content_digest + ":" + (self.server.decision_revision or "initial"))
                self.end_headers(); self.wfile.write(body)
                return
            relative = parsed.path.removeprefix("/human_review/")
            try:
                path = contained(installed, relative)
                allowed = {p.relative_to(installed).as_posix() for p in installed.rglob("*") if p.is_file() and p.suffix in (".js", ".mjs", ".css", ".svg")}
                if relative not in allowed: raise ValueError("Not an installed asset")
            except ValueError:
                self._send_text(404, "Unknown resource"); return
            self._send_file(path)

        def do_POST(self) -> None:
            if not self._authorized(): return
            with self.server.mutation_lock:
                lock = no_links(self.server.original_run / ".decision-lock")
                try:
                    fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                except FileExistsError:
                    self._send_json(409, {"error":"Another review is saving. Reload before retrying; unsaved session decisions are retained."}); return
                try:
                    os.close(fd)
                    if self.path == '/api/session/refresh':
                        snapshot, package = create_snapshot(self.server.original_run)
                        self.server.snapshots.append(snapshot)
                        self.server.RequestHandlerClass=make_handler(Path(snapshot.name))
                        self.server.content_digest=package['run_content_digest']
                        source=decisions_path(self.server.original_run)
                        self.server.decision_revision=digest(source) if source.exists() else None
                        self.server.downloads={}
                        self._send_json(200,{'status':'refreshed'})
                        return
                    expected=self.server.content_digest + ':' + (self.server.decision_revision or 'initial')
                    if self.headers.get('If-Match') != expected:
                        self._send_json(409,{'error':'Review revision changed or is missing. Save unsaved decisions and refresh explicitly.'});return
                    original_package = read_json(review_package_path(self.server.original_run))
                    verify_resources(self.server.original_run, original_package)
                    source = decisions_path(self.server.original_run)
                    revision = digest(source) if source.exists() else None
                    if revision != self.server.decision_revision or original_package.get("run_content_digest") != self.server.content_digest:
                        self._send_json(409, {"error":"Run content or decisions changed. Reload explicitly; session decisions are retained."}); return
                    from path_policy import server_action_context
                    context=server_action_context.set(self.server.session_id)
                    try:self._post()
                    finally:server_action_context.reset(context)
                except ValueError as exc:
                    self._send_json(409, {"error":str(exc)})
                finally:
                    lock.unlink()

        def _post(self) -> None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                length = 0
            if length < 0 or length > 4 * 1024 * 1024:
                self._send_text(413, "Request too large"); return
            body = self.rfile.read(length) if length else b"{}"
            parsed = urlparse(self.path)
            if parsed.path == '/api/proposals/undo':
                try:
                    from uuid import uuid4
                    records = read_jsonl(decisions_path(run_dir))
                    action = json.loads(body.decode('utf-8')).get('action_id')
                    if not action or not records or records[-1].get('action_id') != action or records[-1].get('undo_of') or records[-1].get('server_session_id') != self.server.session_id:
                        raise ValueError('Review changed; only the latest action can be undone.')
                    restored = []
                    undo_id = str(uuid4())
                    for current in [r for r in records if r.get('action_id') == action]:
                        previous = next((r for r in reversed(records) if r.get('proposal_id') == current['proposal_id'] and r.get('action_id') != action), None)
                        restored.append(dict(current, decision=previous['decision'] if previous else 'reopened',
                            edited_value=previous.get('edited_value') if previous else None,
                            resolution_reason=previous.get('resolution_reason') if previous else None,
                            review_decision_id=str(uuid4()), action_id=undo_id, undo_of=action, decided_at=utc_now()))
                    write_latest_decisions(run_dir, restored)
                    self._send_json(200, {'decisions': restored})
                except Exception as exc:
                    self._send_json(409, {'error': str(exc)})
                return
            if parsed.path.startswith("/api/proposals/") and parsed.path.endswith("/decision"):
                try:
                    proposal_id = unquote(parsed.path.removeprefix("/api/proposals/").removesuffix("/decision"))
                    payload = json.loads(body.decode("utf-8"))
                    if not isinstance(payload, dict):
                        raise ValueError("Expected a decision object.")
                    if payload.get("decision") not in DECISIONS - {"reopened"}:
                        raise ValueError(f"Unsupported decision: {payload.get('decision')!r}")
                    proposal_map = {str(proposal.get("proposal_id")): proposal for proposal in _enriched_proposals(run_dir)}
                    proposal = proposal_map.get(proposal_id)
                    if proposal is None:
                        raise ValueError(f"Unknown proposal_id: {proposal_id}")
                    decided_at = utc_now()
                    from uuid import uuid4
                    action_id = str(uuid4())
                    row = {
                        "action_id": action_id,
                        "review_decision_id": stable_id("rev", proposal_id, payload.get("decision"), decided_at),
                        "run_id": proposal.get("run_id") or _review_package(run_dir).get("run_id", run_dir.name),
                        "proposal_id": proposal_id,
                        "cell_id": proposal.get("cell_id"),
                        "decision": payload.get("decision"),
                        "decision_source": payload.get("decision_source") or "human_individual",
                        "resolution_reason": payload.get("resolution_reason"),
                        "edited_value": payload.get("edited_value"),
                        "reviewer_note": payload.get("reviewer_note"),
                        "decided_at": decided_at,
                    }
                    write_latest_decisions(run_dir, [row])
                except Exception as exc:
                    self._send_json(422, {"ok": False, "error": str(exc)})
                    return
                self._send_json(200, row)
                return
            if parsed.path == "/api/decisions":
                try:
                    payload = json.loads(body.decode("utf-8"))
                    rows = payload.get("decisions", []) if isinstance(payload, dict) else payload
                    if not isinstance(rows, list):
                        raise ValueError("Expected a decisions list.")
                    proposals = read_jsonl(proposals_path(run_dir))
                    proposal_ids = {str(proposal.get("proposal_id")) for proposal in proposals if proposal.get("proposal_id")}
                    run_id = str(proposals[0].get("run_id") or run_dir.name) if proposals else run_dir.name
                    for row in rows:
                        if not isinstance(row, dict):
                            raise ValueError("Every decision must be an object.")
                        proposal_id = str(row.get("proposal_id") or "").strip()
                        if not proposal_id:
                            raise ValueError("Every decision must include proposal_id.")
                        if proposal_id not in proposal_ids:
                            raise ValueError(f"Unknown proposal_id: {proposal_id}")
                        if row.get("decision") not in DECISIONS:
                            raise ValueError(f"Unsupported decision: {row.get('decision')!r}")
                        row.setdefault("run_id", run_id)
                        row.setdefault("decision_source", "human_individual")
                        row.setdefault("decided_at", utc_now())
                        row.setdefault("review_decision_id", stable_id("rev", proposal_id, row.get("decision"), row.get("decided_at")))
                    decisions = write_latest_decisions(run_dir, rows)
                except Exception as exc:
                    self._send_json(422, {"ok": False, "error": str(exc)})
                    return
                self._send_json(200, {"ok": True, "decision_count": len(decisions), "decisions": decisions})
                return
            if parsed.path in {"/api/bulk-accept", "/api/proposals/bulk-accept"}:
                try:
                    payload = json.loads(body.decode("utf-8"))
                    proposal_ids = payload.get("proposal_ids", []) if isinstance(payload, dict) else []
                    if not isinstance(proposal_ids, list):
                        raise ValueError("Expected proposal_ids to be a list.")
                    proposals = read_jsonl(proposals_path(run_dir))
                    proposal_map = {str(proposal.get("proposal_id")): proposal for proposal in proposals if proposal.get("proposal_id")}
                    existing_latest = latest_decisions(read_jsonl(decisions_path(run_dir)))
                    run_id = str(proposals[0].get("run_id") or run_dir.name) if proposals else run_dir.name
                    decided_at = utc_now()
                    from uuid import uuid4
                    action_id = str(uuid4())
                    rows = []
                    for raw_id in proposal_ids:
                        proposal_id = str(raw_id or "").strip()
                        proposal = proposal_map.get(proposal_id)
                        if proposal is None or proposal_id in existing_latest:
                            continue
                        rows.append(
                            {
                                "action_id": action_id,
                        "review_decision_id": stable_id("rev", proposal_id, "human_bulk_accept", decided_at),
                                "run_id": run_id,
                                "proposal_id": proposal_id,
                                "cell_id": proposal.get("cell_id"),
                                "decision": "accepted",
                                "decision_source": "human_bulk_accept",
                                "edited_value": None,
                                "reviewer_note": "Bulk accepted in the standalone review UI.",
                                "decided_at": decided_at,
                            }
                        )
                    decisions = write_latest_decisions(run_dir, rows)
                except Exception as exc:
                    self._send_json(422, {"ok": False, "error": str(exc)})
                    return
                self._send_json(200, {"ok": True, "accepted_count": len(rows), "decision_count": len(decisions), "decisions": rows})
                return
            if parsed.path == "/api/proposals/bulk-decision":
                try:
                    payload = json.loads(body.decode("utf-8"))
                    proposal_ids = payload.get("proposal_ids", []) if isinstance(payload, dict) else []
                    decision = str(payload.get("decision") or "") if isinstance(payload, dict) else ""
                    replace_existing = bool(payload.get("replace_existing")) if isinstance(payload, dict) else False
                    if not isinstance(proposal_ids, list):
                        raise ValueError("Expected proposal_ids to be a list.")
                    if decision not in {"accepted", "rejected", "confirmed_no_data"}:
                        raise ValueError(f"Unsupported bulk decision: {decision!r}")
                    proposals = read_jsonl(proposals_path(run_dir))
                    proposal_map = {str(proposal.get("proposal_id")): proposal for proposal in proposals if proposal.get("proposal_id")}
                    existing_latest = latest_decisions(read_jsonl(decisions_path(run_dir)))
                    run_id = str(proposals[0].get("run_id") or run_dir.name) if proposals else run_dir.name
                    decided_at = utc_now()
                    from uuid import uuid4
                    action_id = str(uuid4())
                    rows = []
                    skipped = []
                    for raw_id in dict.fromkeys(proposal_ids):
                        proposal_id = str(raw_id or "").strip()
                        proposal = proposal_map.get(proposal_id)
                        if proposal is None or (proposal_id in existing_latest and not replace_existing):
                            skipped.append(proposal_id)
                            continue
                        rows.append(
                            {
                                "action_id": action_id,
                        "review_decision_id": stable_id("rev", proposal_id, decision, decided_at),
                                "run_id": run_id,
                                "proposal_id": proposal_id,
                                "cell_id": proposal.get("cell_id"),
                                "decision": decision,
                                "decision_source": "human_bulk_selection",
                                "edited_value": None,
                                "reviewer_note": "Applied to an explicit multi-cell selection in the review UI.",
                                "decided_at": decided_at,
                            }
                        )
                    decisions = write_latest_decisions(run_dir, rows)
                except Exception as exc:
                    self._send_json(422, {"ok": False, "error": str(exc)})
                    return
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "run_id": run_id,
                        "decision": decision,
                        "recorded_count": len(rows),
                        "skipped_count": len(skipped),
                        "skipped_proposal_ids": skipped,
                        "decision_count": len(decisions),
                        "decisions": rows,
                    },
                )
                return
            if parsed.path == "/api/export":
                try:
                    options = json.loads(body.decode("utf-8"))
                    replace_hash = options.get("replace_sha256") if isinstance(options, dict) else None
                    if replace_hash is not None and (not isinstance(replace_hash, str) or len(replace_hash) != 64): raise ValueError("Invalid replacement approval")
                    result = apply_decisions(run_dir, use_existing_decisions=True, export=True, output_dir=self.server.export_dir, replace_hash=replace_hash)
                    result["downloads"] = {}
                    for field, media in (("reviewed_table_path", "text/csv; charset=utf-8"), ("audit_log_path", "application/json"), ("diagnostics_path", "application/json")):
                        path = Path(result[field])
                        if field != "reviewed_table_path":
                            path = publish(contained(self.server.original_run, "human_review/" + path.name), path.read_bytes())
                            result[field] = str(path)
                        resource = secrets.token_urlsafe(16)
                        self.server.downloads[resource] = (path, media)
                        result["downloads"][field] = "/api/downloads/" + resource
                except Exception as exc:
                    self._send_json(422, {"ok": False, "error": str(exc)})
                    return
                self._send_json(200, {"ok": True, **result})
                return
            self._send_text(404, f"Not found: {self.path}")

    return ReviewHandler


def create_snapshot(original):
    package=read_json(review_package_path(original));verify_resources(original,package)
    snapshot=tempfile.TemporaryDirectory(prefix='papers-review-')
    target=Path(snapshot.name)
    try:
        paths={'extraction/proposals.jsonl','extraction/evidence.jsonl','human_review/review_package.json','human_review/decisions.jsonl'}
        paths.update(resource['path'] for resource in package['resources'])
        for relative in paths:
            source=contained(original,relative)
            if source.is_file():
                destination=contained(target,relative);destination.parent.mkdir(parents=True,exist_ok=True)
                shutil.copy2(source,destination)
        verify_resources(target,package)
        return snapshot,package
    except BaseException:
        snapshot.cleanup();raise


def serve(run_dir: Path, *, host: str = "127.0.0.1", port: int = 0, open_browser: bool = True, quiet: bool = False, output_dir: Path | None = None) -> tuple[ThreadingHTTPServer, str]:
    if host not in {"127.0.0.1", "localhost"}:
        raise ValueError("Agent-kit review binds to IPv4 loopback only")
    host = "127.0.0.1"
    original = validate_tree(run_dir)
    if (original/".migration-incomplete").exists():raise ValueError("Migration is incomplete; use the unchanged original or a new destination")
    snapshot,package=create_snapshot(original)
    run_dir=Path(snapshot.name)
    server = ThreadingHTTPServer((host, port), make_handler(run_dir))
    server.snapshot = snapshot
    server.snapshots = [snapshot]
    server.original_run = original
    server.content_digest = package["run_content_digest"]
    server.decision_revision = digest(decisions_path(original)) if decisions_path(original).exists() else None
    server.mutation_lock = threading.Lock()
    server.downloads = {}
    server.session_id = secrets.token_urlsafe(24)
    server.export_dir = no_links(output_dir).resolve() if output_dir is not None else contained(original, "exports")
    server.session_token = os.environ.get("PAPER_REVIEW_SESSION_TOKEN") or secrets.token_urlsafe(32)
    if len(server.session_token) < 40: raise ValueError("Invalid launch token")
    server.quiet = quiet
    actual_host, actual_port = server.server_address[:2]
    server.session_host = f"{actual_host}:{actual_port}"
    url = f"http://{server.session_host}/human_review/index.html#session={server.session_token}"
    original_close = server.server_close
    def close():
        original_close()
        for owned in server.snapshots:owned.cleanup()
    server.server_close = close
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    if open_browser:
        webbrowser.open(url)
    return server, url


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Serve a rich papers-to-table agent-kit review bundle.")
    parser.add_argument("--run", required=True, help="Path to the generated review run directory.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host. Keep this on localhost unless you understand the risk.")
    parser.add_argument("--port", type=int, default=0, help="Bind port. 0 chooses a free port.")
    parser.add_argument("--no-open", action="store_true", help="Print URL without opening a browser.")
    parser.add_argument("--output-dir", type=Path, help="Operator-selected export directory.")
    parser.add_argument("--quiet", action="store_true", help="Suppress request logs.")
    args = parser.parse_args(argv)

    if args.host not in {"127.0.0.1", "localhost", "::1"}:
        raise SystemExit("serve_review.py only supports localhost bind addresses.")
    server, url = serve(Path(args.run), host=args.host, port=args.port, open_browser=not args.no_open, quiet=args.quiet, output_dir=args.output_dir)
    print(f"review_url: {url.split(chr(35))[0] if os.environ.get('PAPER_REVIEW_HIDE_SESSION_URL') else url}", flush=True)
    print("Press Ctrl+C to stop.")
    try:
        while True:
            threading.Event().wait(3600)
    except KeyboardInterrupt:
        server.shutdown()
        server.server_close()
        print("stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
