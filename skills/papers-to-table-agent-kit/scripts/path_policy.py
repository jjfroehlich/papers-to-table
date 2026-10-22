"""Artifact paths carry no authority. Operator mappings are separate inputs."""
from pathlib import Path, PureWindowsPath
import copy
import hashlib
import json
import os
import re
import tempfile


from _security import no_links, contained, sha256 as digest, safe_id, ResourceLimits, check_limit


from _security import _atomic_bytes as atomic_write, publish


def mappings(values):
    result = {}
    for value in values:
        key, sep, path = value.partition("=")
        if not sep or not key or key in result: raise ValueError("Use unique --input RESOURCE_ID=PATH values")
        result[key] = Path(path)
    return result


def resources(payload):
    for field in ("source_table_path", "schema_path", "baseline_manifest_path"):
        if payload.get(field): yield field, payload, field
    for pdf in payload.get("pdfs", []):
        if isinstance(pdf, dict) and pdf.get("path"):
            yield "pdf:" + str(pdf.get("pdf_id", "")), pdf, "path"


def stage_inputs(root, payload, approved=None):
    root = no_links(root).resolve()
    payload = copy.deepcopy(payload)
    approved = approved or {}
    planned, errors = [], []
    for key, owner, field in resources(payload):
        try:
            source = no_links(approved[key]).resolve() if key in approved else contained(root, owner[field])
            if not source.is_file(): raise ValueError(f"Input does not exist: {source}")
            planned.append((key, owner, field, source))
        except ValueError as exc:
            errors.append(f"{key}: {exc}")
    if errors: raise ValueError("Inputs require approval:\n" + "\n".join(errors))
    keys = [key for key,*_ in planned]
    if len(keys) != len(set(keys)): raise ValueError("Duplicate resource IDs")
    for key in keys:
        if key.startswith("pdf:"): safe_id(key[4:])
    unknown = set(approved) - {key for key, *_ in planned}
    if unknown: raise ValueError(f"Unknown input resource IDs: {sorted(unknown)}")
    manifest = []
    check_limit(ResourceLimits(), "input_bytes", sum(source.stat().st_size for *_, source in planned))
    for key, owner, field, source in planned:
        check_limit(ResourceLimits(), "file_bytes", source.stat().st_size)
        data = source.read_bytes()
        sha = hashlib.sha256(data).hexdigest()
        suffix = source.suffix.lower()
        if key.startswith("pdf:") and not data.startswith(b"%PDF-"):
            raise ValueError(f"Not a PDF: {key}")
        relative = f"inputs/{sha}{suffix}"
        target = contained(root, relative)
        if target.exists():
            if digest(target) != sha: raise ValueError("Existing input snapshot differs")
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream: stream.write(data)
        owner[field] = relative
        manifest.append({"resource_id":key, "path":relative, "size":len(data), "sha256":sha})
    payload.pop("output_table_path", None)
    payload["resources"] = manifest
    return payload


def package_digest(package):
    # Select substantive data; presentation and generation metadata cannot stale a review.
    excluded = {"run_content_digest", "review_progress", "offline_pdfs", "generated_at", "created_at", "updated_at", "built_at", "data_hashes", "output_table_name", "output_table_path"}
    def normalize(value):
        if isinstance(value, dict): return {k:normalize(v) for k,v in value.items() if k not in excluded}
        if isinstance(value, list): return [normalize(v) for v in value]
        return value
    value = {"digest_version":"run-content-v2", "content":normalize(package)}
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def verify_resources(root, package):
    entries = package.get("resources", [])
    check_limit(ResourceLimits(),"input_bytes",sum(row.get("size",0) for row in entries))
    ids = [r.get("resource_id") for r in entries]
    if len(ids) != len(set(ids)): raise ValueError("Duplicate resource IDs")
    manifest = {r["path"]:r for r in entries}
    references = [p["path"] for p in package.get("pdfs", [])]
    source = package.get("source", {})
    references += [source[f] for f in ("source_table_path", "schema_path", "baseline_manifest_path") if source.get(f)]
    if any(path not in manifest for path in references): raise ValueError("Incomplete resource manifest; rebuild with approved inputs")

    if set(package.get('data_hashes',{})) != {'extraction/proposals.jsonl','extraction/evidence.jsonl'}:
        raise ValueError('Incomplete normalized data hashes')
    for relative, sha in package.get("data_hashes", {}).items():
        if digest(contained(root, relative)) != sha: raise ValueError("Normalized run data changed; rebuild")
    for resource in package.get("resources", []):
        path = contained(root, resource["path"])
        check_limit(ResourceLimits(),"file_bytes",path.stat().st_size)
        if path.stat().st_size != resource["size"] or digest(path) != resource["sha256"]:
            raise ValueError("Input snapshot changed; rebuild after reviewing inputs")
    for pdf in package.get("pdfs", []):
        path = contained(root, pdf["path"])
        if not path.read_bytes().startswith(b"%PDF-"): raise ValueError("Invalid PDF resource")
    expected = package.get("run_content_digest")
    if not expected or package_digest(package) != expected:
        raise ValueError("Missing or changed run digest; rebuild or migrate the run")


def validate_tree(root):
    root = no_links(root)
    for directory, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files: no_links(Path(directory) / name)
    return root.resolve()


from contextvars import ContextVar
from functools import wraps
server_action_context=ContextVar('kit_server_session',default=None)
_held_mutations=ContextVar('kit_mutations',default=frozenset())

def locked_run(function):
    @wraps(function)
    def wrapped(run_dir,*args,**kwargs):
        root=no_links(run_dir).resolve();key=str(root)
        if key in _held_mutations.get():return function(root,*args,**kwargs)
        lock=contained(root,'.decision-lock');lock.parent.mkdir(parents=True,exist_ok=True)
        try:fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600)
        except FileExistsError:raise ValueError('Concurrent review/build; refresh explicitly before retrying')
        os.close(fd);token=_held_mutations.set(_held_mutations.get()|{key})
        try:return function(root,*args,**kwargs)
        finally:
            _held_mutations.reset(token);lock.unlink()
    return wrapped
