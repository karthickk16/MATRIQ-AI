"""Run with: python -m uvicorn backend.main:app --reload"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from pathlib import Path
import sqlite3

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from backend import database
from backend.services.importer import MAX_UPLOAD_BYTES, ImportValidationError, parse_materials


class ImportBodyLimit:
    """Bound the request before multipart parsing can spool a large file to disk."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"].rstrip("/") != "/api/import":
            return await self.app(scope, receive, send)
        body = bytearray()
        # Allow modest multipart headers in addition to the 5 MB file itself.
        limit = MAX_UPLOAD_BYTES + 64 * 1024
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
    app.state.db_path = database.get_db_path()
    await run_in_threadpool(database.initialize, app.state.db_path)
    yield


app = FastAPI(title="MATRIQ AI — Day 1", lifespan=lifespan)
app.add_middleware(ImportBodyLimit)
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
def health():
    return {"status": "ok"}


@app.get("/api/materials")
def materials(request: Request, limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0)):
    return database.list_materials(request.app.state.db_path, limit, offset)


@app.get("/api/stats")
def stats(request: Request):
    return database.get_stats(request.app.state.db_path)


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
