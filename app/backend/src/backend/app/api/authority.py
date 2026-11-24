"""Session-owned capabilities. Imported artifacts cannot expand their authority."""
from contextvars import ContextVar
from pathlib import Path
import json, os, secrets, threading, time
from fastapi import HTTPException, Request
from .._security import no_links, contained, safe_id, sha256, ResourceLimits, SecurityPolicyError

registry_context = ContextVar("root_registry", default=None)

class Registry:
    def __init__(self, roots):
        self.limits = ResourceLimits(**json.loads(os.environ.get("PAPER_APP_RESOURCE_LIMITS", "{}")))
        self.session_id = secrets.token_urlsafe(24)
        self.lock = threading.RLock(); self.roots = {}; self.runs = {}; self.challenges = {}; self.inputs = {}; self.staged = {}; self.preflights = {}
        for root in roots: self.register_root(root)
    def register_root(self, path):
        path = no_links(path).resolve()
        with self.lock:
            for handle, existing in self.roots.items():
                if existing == path: return handle
            handle = secrets.token_urlsafe(24); self.roots[handle] = path; return handle
    def root(self, handle=None):
        with self.lock:
            if handle is None: handle = next(iter(self.roots), None)
            if handle not in self.roots: raise HTTPException(403,"Unknown root handle; approve the folder for this session")
            return no_links(self.roots[handle]).resolve()
    def register_run(self, root_handle, run_id):
        safe_id(run_id); path = contained(self.root(root_handle), run_id)
        if (path/'.migration-incomplete').exists(): raise SecurityPolicyError('Migration is incomplete; original run is unchanged')
        with self.lock:
            for handle, entry in self.runs.items():
                if entry == (root_handle, run_id): return handle
            handle = secrets.token_urlsafe(24); self.runs[handle] = (root_handle,run_id); return handle
    def run(self, handle):
        with self.lock:
            if handle not in self.runs: raise HTTPException(403,"Unknown run handle; refresh the run list")
            root_handle, run_id = self.runs[handle]
            return self.root(root_handle), safe_id(run_id)
    def prepare(self, kind, value):
        token = secrets.token_urlsafe(32)
        with self.lock: self.challenges[token] = (time.monotonic()+120,kind,value)
        return token
    def consume(self, token, kind):
        with self.lock: challenge = self.challenges.pop(token,None)
        if challenge is None or challenge[0] < time.monotonic() or challenge[1]!=kind:
            raise HTTPException(409,"Approval expired, was already used, or belongs to another action")
        return challenge[2]
    def info(self):
        return {"roots":[{"root_handle":h,"path":str(p)} for h,p in self.roots.items()]}

def initial_registry():
    roots=json.loads(os.environ.get("PAPER_APP_APPROVED_ROOTS", '["./runs"]'))
    if not isinstance(roots,list) or not roots: raise RuntimeError("Launcher must approve at least one output root")
    return Registry(roots)

async def approved_root(request: Request, root_handle: str | None = None):
    if 'output_dir' in request.query_params: raise HTTPException(400,"Path-based API access was removed; use root_handle/run_handle")
    registry=request.app.state.authority
    run_handle=request.path_params.get("run_handle")
    if run_handle:
        root,_=registry.run(run_handle)
        if root_handle is not None and registry.root(root_handle)!=root: raise HTTPException(403,"Run belongs to a different root")
        return str(root)
    return str(registry.root(root_handle))

async def approved_run(request: Request):
    _,run_id=request.app.state.authority.run(request.path_params.get("run_handle"))
    return run_id
