"""Day 3 routes. Lists are summaries; detail loads evidence from stored snapshots."""

from fastapi import APIRouter, Body, HTTPException, Path, Query, Request
from typing import Literal

from backend.matching_lock import MatchingBusy
from backend.services.matching_config import Classification, MatchingConfig
from backend.services.matching_service import MatchingRunError, list_matches, match_details, matching_stats, run_matching

router = APIRouter(tags=["Day 3 matching"])
SortOrder = Literal["score_desc", "score_asc", "newest", "oldest", "classification"]


def lookup(call, *args, **kwargs):
    try:
        return call(*args, **kwargs)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/api/matching/run")
def matching_run(request: Request, options: MatchingConfig | None = Body(default=None)):
    try:
        return run_matching(request.app.state.db_path, options or MatchingConfig())
    except MatchingBusy as exc:
        raise HTTPException(409, str(exc)) from exc
    except MatchingRunError as exc:
        raise HTTPException(exc.status_code, {"message": str(exc), "run_id": exc.run_id}) from exc


@router.get("/api/matching/stats")
def stats(request: Request, run_id: int | None = Query(None, gt=0, le=2**63-1)):
    return lookup(matching_stats, request.app.state.db_path, run_id)


@router.get("/api/matches")
def matches(request: Request, run_id: int | None = Query(None, gt=0, le=2**63-1),
            classification: Classification | None = None, category: str | None = Query(None, max_length=200),
            source: str | None = Query(None, max_length=200), limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0),
            search: str | None = Query(None, max_length=200), conflict_type: str | None = Query(None, max_length=100),
            sort: SortOrder = "score_desc", include_materials: bool = False):
    return lookup(list_matches, request.app.state.db_path, run_id=run_id,
                  classification=classification.value if classification else None, category=category, source=source, limit=limit, offset=offset,
                  search=search, conflict_type=conflict_type, sort=sort, include_materials=include_materials)


@router.get("/api/matches/{match_id}")
def details(request: Request, match_id: int = Path(gt=0, le=2**63-1)):
    return lookup(match_details, request.app.state.db_path, match_id)


@router.get("/api/conflicts")
def conflicts(request: Request, run_id: int | None = Query(None, gt=0, le=2**63-1),
              category: str | None = Query(None, max_length=200), source: str | None = Query(None, max_length=200),
              limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0),
              search: str | None = Query(None, max_length=200), conflict_type: str | None = Query(None, max_length=100),
              sort: SortOrder = "score_desc", include_materials: bool = False):
    return lookup(list_matches, request.app.state.db_path, run_id=run_id,
                  classification=Classification.SPECIFICATION_CONFLICT.value, category=category, source=source, limit=limit, offset=offset,
                  search=search, conflict_type=conflict_type, sort=sort, include_materials=include_materials)
