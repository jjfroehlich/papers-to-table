"""Compare-and-swap review mutations under a cross-process per-run lock."""
import os, re, hashlib
from starlette.responses import JSONResponse
from .._security import contained, sha256
from ..decision_binding import content_digest, held_review_lock

class ReviewRevision:
    def __init__(self, app, authority): self.app, self.authority = app, authority
    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http': return await self.app(scope, receive, send)
        match = re.match(r'^/api/runs/([^/]+)/(proposals|review-table|export-candidates|export-preview|rerun|export)(?:/|$)', scope['path'])
        if not match or match[1] not in self.authority.runs: return await self.app(scope, receive, send)
        root, run_id = self.authority.run(match[1]); run = contained(root, run_id)
        if not run.is_dir(): return await self.app(scope,receive,send)
        decisions = contained(run, 'review/decisions.jsonl')
        def revision():
            value = content_digest(run) + ':' + (sha256(decisions) if decisions.exists() else '')
            return hashlib.sha256(value.encode()).hexdigest()
        lock = None
        lock_context = None
        try:
            if scope['method'] == 'POST':
                lock = contained(run, 'review/.decision-lock'); lock.parent.mkdir(parents=True, exist_ok=True)
                try: fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
                except FileExistsError:
                    lock = None
                    return await JSONResponse({'detail':'Concurrent review save; reload before retrying.'},status_code=409)(scope,receive,send)
                os.close(fd)
                lock_context = held_review_lock.set(str(run))
                if dict(scope.get('headers',[])).get(b'if-match',b'').decode() != revision():
                    return await JSONResponse({'detail':'Review changed or revision missing. Reload explicitly; keep unsaved decisions for recovery.'},status_code=409)(scope,receive,send)
            current = revision()
            async def response(message):
                if message['type'] == 'http.response.start':
                    message.setdefault('headers',[]).append((b'x-decision-revision', (revision() if scope['method']=='POST' else current).encode()))
                await send(message)
            return await self.app(scope,receive,response)
        except (ValueError, FileNotFoundError) as exc:
            return await JSONResponse({'detail':str(exc)},status_code=422)(scope,receive,send)
        finally:
            if lock_context is not None: held_review_lock.reset(lock_context)
            if lock is not None: lock.unlink()
