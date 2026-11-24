from __future__ import annotations

from fastapi import FastAPI
from .authority import initial_registry
from .local_security import LocalSecurity, session_configuration
from fastapi.middleware.cors import CORSMiddleware

from ..run_executor import LocalAsyncRunExecutor, configure_run_executor
from ..runner import run_pipeline
from ..settings import load_app_settings
from .routers import assets, events, exports, health, matching, review, runs, setup


def create_app() -> FastAPI:
    token, origins = session_configuration()
    settings = load_app_settings()
    authority = initial_registry()
    app = FastAPI(title='Extract Structured Info from Papers', version='0.1.0')
    from .revision import ReviewRevision
    app.add_middleware(ReviewRevision, authority=authority)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_methods=settings.cors_allowed_methods,
        allow_headers=settings.cors_allowed_headers,
        allow_credentials=settings.cors_allow_credentials,
        expose_headers=["Content-Disposition", "X-Decision-Revision"],
    )
    app.add_middleware(LocalSecurity, token=token, origins=origins, authority=authority)
    from fastapi.responses import JSONResponse
    from .._security import ResourceLimitExceeded, SecurityPolicyError
    @app.exception_handler(ResourceLimitExceeded)
    async def limit_error(request, exc):
        return JSONResponse({'detail': exc.detail}, status_code=413)
    @app.exception_handler(FileNotFoundError)
    async def missing_input(request, exc):
        from pathlib import Path
        raw = getattr(exc, "filename", None) or (exc.args[0] if exc.args else "")
        leaf = Path(str(raw)).name if raw else ""
        detail = f"Required input or artifact was not found: {leaf}" if leaf else "Required input or artifact file was not found"
        return JSONResponse({"detail": detail}, status_code=422)
    @app.exception_handler(SecurityPolicyError)
    async def policy_error(request, exc):
        return JSONResponse({'detail': str(exc)}, status_code=422)
    app.state.authority = authority
    configure_run_executor(LocalAsyncRunExecutor(pipeline_runner=run_pipeline))
    app.state.app_settings = settings
    app.include_router(health.router)
    app.include_router(setup.router)
    # Register the static event-stream route before /api/runs/{run_id}.
    app.include_router(events.router)
    app.include_router(runs.router)
    app.include_router(matching.router)
    app.include_router(review.router)
    app.include_router(assets.router)
    app.include_router(exports.router)
    return app
