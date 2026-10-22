"""Fail-closed local API boundary; never trust forwarded client identity."""
import ipaddress
import os
import re
import secrets
from urllib.parse import urlsplit
from starlette.responses import JSONResponse


def loopback(value):
    try:
        return ipaddress.ip_address(value).is_loopback
    except ValueError:
        return value == "localhost"


class LocalSecurity:
    def __init__(self, app, token, origins, authority=None):
        self.app, self.token, self.origins = app, token, set(origins)
        self.authority = authority

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        headers = dict(scope.get("headers", []))
        host = headers.get(b"host", b"").decode("latin1")
        try:
            host_ok = bool(re.fullmatch(r"(?:127\.0\.0\.1|localhost|\[::1\])(?::[0-9]{1,5})?", host))
        except ValueError:
            host_ok = False
        peer = (scope.get("client") or ("", 0))[0]
        origin = headers.get(b"origin", b"").decode("latin1")
        status = None
        if not loopback(peer) or not host_ok or any(k in headers for k in (b"forwarded", b"x-forwarded-for", b"x-forwarded-host")):
            status = 403
        elif origin and origin not in self.origins:
            status = 403
        elif scope["method"] == "OPTIONS":
            if not origin or headers.get(b"access-control-request-method") not in (b"GET", b"POST"):
                status = 403
        elif scope["path"] != "/api/health" or scope["method"] != "GET":
            supplied = headers.get(b"authorization", b"").decode("latin1")
            if not secrets.compare_digest(supplied.encode("utf-8"), ("Bearer " + self.token).encode("utf-8")):
                status = 401
        if not status and scope['method'] in ('POST','PUT','PATCH') and scope['path'] != '/api/staged-inputs':
            content_type=headers.get(b'content-type',b'').split(b';',1)[0].strip().lower()
            length=headers.get(b'content-length',b'0')
            if (length != b'0' or b'transfer-encoding' in headers) and content_type != b'application/json': status=415
        if status:
            return await JSONResponse({"detail": "Local session authorization required"}, status_code=status)(scope, receive, send)
        async def secure_send(message):
            if message["type"] == "http.response.start":
                message.setdefault("headers", []).extend([(b"x-content-type-options", b"nosniff"), (b"referrer-policy", b"no-referrer")])
            await send(message)
        # Bound bytes before Starlette materializes multipart uploads, even for chunked bodies.
        import tempfile
        from .._security import ResourceLimits
        limits = self.authority.limits if self.authority else ResourceLimits()
        maximum = limits.upload_bytes if scope['path'] == '/api/staged-inputs' else 4*1024*1024
        body = tempfile.SpooledTemporaryFile(max_size=1024*1024)
        total = 0
        if scope['method'] in ('POST','PUT','PATCH'):
            while True:
                message = await receive()
                if message['type'] == 'http.disconnect':
                    body.close(); return
                chunk = message.get('body', b''); total += len(chunk)
                if total > maximum:
                    body.close()
                    return await JSONResponse({'detail':{'code':'resource_limit_exceeded','limit':'request_bytes','observed':total,'maximum':maximum}},status_code=413)(scope,receive,send)
                body.write(chunk)
                if not message.get('more_body',False): break
            if total and scope['path'] != '/api/staged-inputs' and headers.get(b'content-type',b'').split(b';',1)[0].strip().lower() != b'application/json':
                body.close()
                return await JSONResponse({'detail':'JSON content type required'},status_code=415)(scope,receive,send)
        body.seek(0)
        async def bounded_receive():
            chunk=body.read(65536)
            return {'type':'http.request','body':chunk,'more_body':body.tell()<total}
        from .authority import registry_context
        context_token = registry_context.set(self.authority)
        try: await self.app(scope, bounded_receive if scope['method'] in ('POST','PUT','PATCH') else receive, secure_send)
        finally:
            registry_context.reset(context_token)
            body.close()


def session_configuration():
    token = os.environ.get("PAPER_APP_SESSION_TOKEN", "")
    origins = os.environ.get("PAPER_APP_CORS_ORIGINS", "").split(",")
    if len(token) < 40 or not origins or any(not loopback(urlsplit(o).hostname or "") or urlsplit(o).scheme != "http" for o in origins):
        raise RuntimeError("Start through python scripts/papers_to_table.py review: a local session token and exact frontend origin are required.")
    return token, origins
