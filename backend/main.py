"""Run with: python -m uvicorn backend.main:app --reload"""

from contextlib import asynccontextmanager
from contextlib import closing
from datetime import datetime, timezone
import logging
from pathlib import Path
import sqlite3
import json

from fastapi import Body, FastAPI, File, HTTPException, Path as PathParameter, Query, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend import database
from backend.access import AccessSettings, DemoAccessMiddleware
from backend.runtime import startup_diagnostics
from backend.matching_api import router as matching_router
from backend.governance_api import router as governance_router
from backend.services.matching_service import recover_matching_runs
from backend.services.importer import MAX_UPLOAD_BYTES, ImportValidationError, parse_materials
from backend.services.normalization_service import material_attributes, normalization_stats, normalize_records


class ImportBodyLimit:
    """Bound the request before multipart parsing can spool a large file to disk."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "").rstrip("/")
        is_decision = path.startswith('/api/approvals/') and path.endswith('/decision')
        if scope["type"] != "http" or scope["method"] != "POST" or not (path in ("/api/import", "/api/normalize", "/api/matching/run") or is_decision):
            return await self.app(scope, receive, send)
        body = bytearray()
        # Allow modest multipart headers in addition to the 5 MB file itself.
        limit = MAX_UPLOAD_BYTES + 64 * 1024 if path == "/api/import" else 64 * 1024
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > limit:
                response = JSONResponse({"detail": "Upload request exceeds the allowed size."}, status_code=413)
                return await response(scope, receive, send)
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        async def replay():
            nonlocal body
            if body is not None:
                message = {"type": "http.request", "body": bytes(body), "more_body": False}
                body = None
                return message
            return await receive()

        await self.app(scope, replay, send)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Fail closed before touching storage if public demo configuration is incomplete.
    logging.getLogger(__name__).warning('MATRIQ startup diagnostics: %s', json.dumps(startup_diagnostics()))
    app.state.access_settings = AccessSettings.from_environment()
    app.state.db_path = database.get_db_path()
    app.state.seeded_records = await run_in_threadpool(database.initialize, app.state.db_path,
        app.state.access_settings.ephemeral_demo)
    if app.state.access_settings.ephemeral_demo:
        logging.getLogger(__name__).warning('Synthetic ephemeral demo: temporary data may reset; seeded %d records.', app.state.seeded_records)
    await run_in_threadpool(recover_matching_runs, app.state.db_path)
    yield


app = FastAPI(title="MATRIQ AI — Days 1–4 synthetic demo", lifespan=lifespan)
app.include_router(matching_router)
app.include_router(governance_router)
app.add_middleware(ImportBodyLimit)
app.add_middleware(DemoAccessMiddleware)
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.exception_handler(sqlite3.Error)
async def database_error_handler(request: Request, exc: sqlite3.Error):
    # Keep API errors readable by the frontend without exposing SQL or file paths.
    logging.getLogger(__name__).error("SQLite operation failed", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "A database error occurred. Please try again."})


@app.get("/", response_class=FileResponse)
def home():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/api/health")
def health(request: Request):
    # Read-only storage/schema probe: a missing disk must not look healthy or
    # silently create a replacement database during a readiness check.
    try:
        with closing(sqlite3.connect(request.app.state.db_path.as_uri()+'?mode=ro',uri=True,timeout=1)) as connection:
            connection.execute('SELECT 1 FROM materials LIMIT 1').fetchone()
    except sqlite3.Error:
        return JSONResponse({'status':'unavailable'},status_code=503)
    return {"status": "ok"}


@app.get("/api/materials")
def materials(request: Request, limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0), include_normalization: bool = False):
    return database.list_materials(request.app.state.db_path, limit, offset, include_normalization)


@app.get('/api/runtime')
def runtime_info(request: Request):
    # Authenticated operational notice only; never expose credentials or paths.
    ephemeral = request.app.state.access_settings.ephemeral_demo
    return {'ephemeral_storage': ephemeral, 'data_may_reset': ephemeral,
            'message': 'Temporary cloud demo: data, approvals and audit history may reset on restart, redeploy or inactivity.' if ephemeral else ''}


@app.get("/api/stats")
def stats(request: Request):
    return database.get_stats(request.app.state.db_path)


class NormalizeRequest(BaseModel):
    """An omitted body processes at most 1,000 pending records."""
    model_config = ConfigDict(extra="forbid")
    reprocess: bool = Field(default=False, strict=True)
    material_ids: list[int] | None = Field(default=None, min_length=1, max_length=1000)
    limit: int = Field(default=1000, ge=1, le=10000, strict=True)

    @field_validator("material_ids", mode="before")
    @classmethod
    def validate_ids(cls, value):
        if value is not None:
            if not isinstance(value, list) or any(type(item) is not int or item <= 0 or item > 2**63 - 1 for item in value):
                raise ValueError("material_ids must contain positive integer IDs")
            if len(set(value)) != len(value):
                raise ValueError("material_ids must not contain duplicates")
        return value


@app.post("/api/normalize")
def normalize(request: Request, options: NormalizeRequest | None = Body(default=None)):
    options = options or NormalizeRequest()
    try:
        return normalize_records(request.app.state.db_path, **options.model_dump())
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/api/normalization/stats")
def normalization_summary(request: Request):
    return normalization_stats(request.app.state.db_path)


@app.get("/api/materials/{material_id}/attributes")
def attributes(request: Request, material_id: int = PathParameter(gt=0, le=2**63 - 1)):
    result = material_attributes(request.app.state.db_path, material_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Material not found.")
    return result


@app.post("/api/import", status_code=201)
async def import_file(request: Request, file: UploadFile = File(...)):
    try:
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        # Store only the filename, never a client-supplied directory path.
        filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        records = await run_in_threadpool(parse_materials, content, filename)
        timestamp = datetime.now(timezone.utc).isoformat()
        await run_in_threadpool(database.insert_materials, request.app.state.db_path, records, filename, timestamp)
        return {"imported_count": len(records), "source_filename": filename, "imported_at": timestamp}
    except ImportValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    finally:
        await file.close()
