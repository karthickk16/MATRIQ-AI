"""Run with: python -m uvicorn backend.main:app --reload"""

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
from pathlib import Path
import sqlite3

from fastapi import Body, FastAPI, File, HTTPException, Path as PathParameter, Query, Request, UploadFile
from pydantic import BaseModel, ConfigDict, Field, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from backend import database
from backend.services.importer import MAX_UPLOAD_BYTES, ImportValidationError, parse_materials
from backend.services.normalization_service import material_attributes, normalization_stats, normalize_records


class ImportBodyLimit:
    """Bound the request before multipart parsing can spool a large file to disk."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get("path", "").rstrip("/")
        if scope["type"] != "http" or scope["method"] != "POST" or path not in ("/api/import", "/api/normalize", "/api/inventory/import"):
            return await self.app(scope, receive, send)
        body = bytearray()
        # Allow modest multipart headers in addition to the 5 MB file itself.
        limit = MAX_UPLOAD_BYTES + 64 * 1024 if path in ("/api/import", "/api/inventory/import") else 64 * 1024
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


app = FastAPI(title="MATRIQ AI", lifespan=lifespan)
app.add_middleware(ImportBodyLimit)
# Lets the frontend run from VS Code Live Server (e.g. http://127.0.0.1:5500)
# while calling this API. Only local origins are allowed.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^http://(localhost|127\.0\.0\.1)(:\d+)?$",
    allow_methods=["*"],
    allow_headers=["*"],
)
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"
app.mount("/static", StaticFiles(directory=FRONTEND_DIR), name="static")


@app.exception_handler(sqlite3.Error)
async def database_error_handler(request: Request, exc: sqlite3.Error):
    # Keep API errors readable by the frontend without exposing SQL or file paths.
    logging.getLogger(__name__).error("SQLite operation failed", exc_info=exc)
    return JSONResponse(status_code=500, content={"detail": "A database error occurred. Please try again."})


@app.get("/", response_class=HTMLResponse)
def home():
    # index.html uses relative asset paths so it also works in Live Server.
    # When served here, point them at /static and use same-origin API calls.
    html = (FRONTEND_DIR / "index.html").read_text(encoding="utf-8")
    html = html.replace('content="http://127.0.0.1:8000"', 'content=""', 1)
    for asset in ("style.css", "app.js", "day3.js"):
        html = html.replace(f'="{asset}"', f'="/static/{asset}"')
    return HTMLResponse(html)


@app.get("/api/health")
def health():
    return {"status": "ok"}


@app.get("/api/materials")
def materials(request: Request, limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0), include_normalization: bool = False):
    return database.list_materials(request.app.state.db_path, limit, offset, include_normalization)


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


# ---------------------------------------------------------------------------
# Day 3: matching, review, CNMC, legacy mapping and procurement intelligence
# ---------------------------------------------------------------------------
from typing import Literal  # noqa: E402

from backend.services import cnmc as cnmc_service  # noqa: E402
from backend.services import matching as matching_service  # noqa: E402
from backend.services import procurement as procurement_service  # noqa: E402


class MatchRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    top_k: int = Field(default=matching_service.TOP_K, ge=1, le=50, strict=True)
    auto_approve: bool = Field(default=True, strict=True)


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "reject"]
    reviewer: str = Field(default="data.steward", min_length=1, max_length=80)
    comment: str | None = Field(default=None, max_length=2000)


class BulkDecisionRequest(DecisionRequest):
    ids: list[int] = Field(min_length=1, max_length=1000)


@app.get("/api/matching/config")
def matching_config():
    return {"version": matching_service.MATCHING_VERSION,
            "weights": {"semantic": matching_service.W_SEMANTIC, "attribute": matching_service.W_ATTRIBUTE,
                        "evidence": matching_service.W_EVIDENCE},
            "thresholds": {"auto": matching_service.AUTO_THRESHOLD, "manual": matching_service.MANUAL_THRESHOLD},
            "top_k": matching_service.TOP_K,
            "embeddings": matching_service.Embedder().backend}


@app.post("/api/matching/run")
def matching_run(request: Request, options: MatchRunRequest | None = Body(default=None)):
    """Steps 4-9, then auto-maps pairs at >= 97% with nothing left open."""
    options = options or MatchRunRequest()
    result = matching_service.run_matching(request.app.state.db_path, k=options.top_k)
    result["auto_approved"] = cnmc_service.auto_approve(request.app.state.db_path) if options.auto_approve else 0
    return result


@app.get("/api/matching/candidates")
def matching_candidates(request: Request,
                        status: Literal["pending", "blocked", "approved", "auto_approved", "rejected"] | None = None,
                        route: Literal["auto", "manual", "expert"] | None = None,
                        limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    return cnmc_service.list_candidates(request.app.state.db_path, status, route, limit, offset)


@app.get("/api/matching/candidates/{candidate_id}")
def matching_candidate(request: Request, candidate_id: int = PathParameter(gt=0, le=2**63 - 1)):
    result = cnmc_service.get_candidate(request.app.state.db_path, candidate_id)
    if result is None:
        raise HTTPException(status_code=404, detail="Candidate not found.")
    return result


@app.post("/api/matching/candidates/bulk")
def matching_bulk(request: Request, body: BulkDecisionRequest):
    done, errors = [], []
    for candidate_id in body.ids:
        try:
            done.append(cnmc_service.decide(request.app.state.db_path, candidate_id, body.action, body.reviewer, body.comment))
        except (LookupError, cnmc_service.DecisionError) as exc:
            errors.append({"id": candidate_id, "detail": str(exc)})
    return {"done": done, "errors": errors}


@app.post("/api/matching/candidates/{candidate_id}/decision")
def matching_decide(request: Request, body: DecisionRequest, candidate_id: int = PathParameter(gt=0, le=2**63 - 1)):
    try:
        return cnmc_service.decide(request.app.state.db_path, candidate_id, body.action, body.reviewer, body.comment)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except cnmc_service.DecisionError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@app.post("/api/cnmc/finalize")
def cnmc_finalize(request: Request):
    """Issue a CNMC to every normalized material with no open candidate (unique items)."""
    return {"created": cnmc_service.finalize_unique(request.app.state.db_path)}


@app.get("/api/cnmc")
def cnmc_list(request: Request, q: str | None = Query(None, max_length=100),
              limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    return cnmc_service.list_cnmc(request.app.state.db_path, q, limit, offset)


@app.get("/api/cnmc/{code}")
def cnmc_detail(request: Request, code: str = PathParameter(max_length=40)):
    result = cnmc_service.get_cnmc(request.app.state.db_path, code)
    if result is None:
        raise HTTPException(status_code=404, detail="CNMC not found.")
    return result


@app.get("/api/legacy-map")
def legacy_mapping(request: Request, limit: int = Query(500, ge=1, le=5000), offset: int = Query(0, ge=0)):
    return cnmc_service.legacy_map(request.app.state.db_path, limit, offset)


@app.get("/api/lookup")
def legacy_lookup(request: Request, cpse: str = Query(min_length=1, max_length=100),
                  code: str = Query(min_length=1, max_length=100)):
    result = cnmc_service.lookup(request.app.state.db_path, cpse, code)
    if result is None:
        raise HTTPException(status_code=404, detail="Legacy code not found.")
    return result


@app.post("/api/inventory/import", status_code=201)
async def inventory_import(request: Request, file: UploadFile = File(...)):
    try:
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        filename = (file.filename or "").replace("\\", "/").rsplit("/", 1)[-1]
        if not filename.lower().endswith(".csv"):
            raise ImportValidationError("Inventory snapshots must be .csv files.", 415)
        records = await run_in_threadpool(procurement_service.parse_inventory, content)
        return await run_in_threadpool(procurement_service.import_inventory, request.app.state.db_path, records, filename)
    except ImportValidationError as exc:
        raise HTTPException(status_code=exc.status_code, detail=str(exc)) from exc
    finally:
        await file.close()


@app.get("/api/procurement/insights")
def procurement_insights(request: Request):
    return procurement_service.insights(request.app.state.db_path)


@app.get("/api/overview")
def overview(request: Request):
    return procurement_service.overview(request.app.state.db_path)


@app.get("/api/audit")
def audit_log(request: Request, limit: int = Query(100, ge=1, le=1000)):
    return cnmc_service.recent_audit(request.app.state.db_path, limit)
