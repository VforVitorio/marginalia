"""FastAPI app: mount the API routers and serve the built frontend in production.

Dev: Vite serves the UI on :5173 and proxies ``/api`` here. Prod/daily: ``frontend/dist`` is served
from this same process, so the whole app is one URL (docs/ARCHITECTURE.md §8).
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from marginalia.api import chatgpt, jobs, paths, providers
from marginalia.config import migrate_legacy_api_keys


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    """Move legacy OCR keys into the OS credential store before serving requests."""
    await asyncio.to_thread(migrate_legacy_api_keys)
    yield


app = FastAPI(title="marginalia", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError) -> Response:
    """Avoid echoing malformed API-key submissions back to the browser."""
    if getattr(request.scope.get("route"), "name", None) == "set_key":
        return JSONResponse(status_code=422, content={"detail": "Enter a valid API key."})
    return await request_validation_exception_handler(request, exc)


app.include_router(providers.router, prefix="/api")
app.include_router(chatgpt.router, prefix="/api")
app.include_router(jobs.router, prefix="/api")
app.include_router(paths.router, prefix="/api")

_FRONTEND_DIST = Path("frontend/dist")
if _FRONTEND_DIST.is_dir():  # present only after `npm run build`; in dev Vite owns the UI
    app.mount("/", StaticFiles(directory=_FRONTEND_DIST, html=True), name="spa")
