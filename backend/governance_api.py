"""Persistent Day 4 prototype APIs. No authenticated identity or deployment."""

import sqlite3
from typing import Literal
from fastapi import APIRouter, HTTPException, Path, Query, Request
from fastapi.responses import Response

from backend.review_models import DecisionRequest, Status
from backend.services.exports import build_export
from backend.services.matching_config import Classification
from backend.services.governance import GovernanceError, decide
from backend.services.governance_queries import analytics, audit_log, list_approvals, list_unified, unified_detail

router=APIRouter(tags=['Day 4 governance'])


def perform(function,*args,**kwargs):
    try: return function(*args,**kwargs)
    except GovernanceError as exc: raise HTTPException(exc.status,exc.detail) from exc
    except LookupError as exc: raise HTTPException(404,str(exc)) from exc
    except sqlite3.OperationalError as exc:
        if 'locked' in str(exc).lower() or 'busy' in str(exc).lower():
            raise HTTPException(409,'Another database write is in progress. Retry with the same idempotency key.') from exc
        raise


@router.get('/api/approvals')
def approvals(request:Request,run_id:int|None=Query(None,gt=0,le=2**63-1),status:Status|None=None,
              classification:Classification|None=None,
              search:str|None=Query(None,max_length=200),sort:Literal['score_desc','score_asc','newest','oldest','status']='score_desc',
              category:str|None=Query(None,max_length=200),source:str|None=Query(None,max_length=200),
              limit:int=Query(100,ge=1,le=1000),offset:int=Query(0,ge=0)):
    return perform(list_approvals,request.app.state.db_path,run_id=run_id,status=status,
                   classification=classification.value if classification else None,
                   category=category,source=source,search=search,sort=sort,limit=limit,offset=offset)


@router.post('/api/approvals/{candidate_id}/decision')
def decision(request:Request,options:DecisionRequest,candidate_id:int=Path(gt=0,le=2**63-1)):
    return perform(decide,request.app.state.db_path,candidate_id,options)


@router.get('/api/unified-materials')
def unified_materials(request:Request,category:str|None=Query(None,max_length=200),source:str|None=Query(None,max_length=200),
                      search:str|None=Query(None,max_length=200),
                      limit:int=Query(100,ge=1,le=1000),offset:int=Query(0,ge=0)):
    return perform(list_unified,request.app.state.db_path,category=category,source=source,search=search,limit=limit,offset=offset)


@router.get('/api/unified-materials/{unified_id}')
def unified_material(request:Request,unified_id:int=Path(gt=0,le=2**63-1)):
    return perform(unified_detail,request.app.state.db_path,unified_id)


@router.get('/api/audit-log')
def events(request:Request,reviewer:str|None=Query(None,max_length=200),action:Literal['approved','rejected','deferred']|None=None,
           unified_id:int|None=Query(None,gt=0,le=2**63-1),
           candidate_id:int|None=Query(None,gt=0,le=2**63-1),limit:int=Query(100,ge=1,le=1000),offset:int=Query(0,ge=0)):
    return perform(audit_log,request.app.state.db_path,reviewer=reviewer,action=action,candidate_id=candidate_id,unified_id=unified_id,limit=limit,offset=offset)


@router.get('/api/analytics')
def summary(request:Request): return perform(analytics,request.app.state.db_path)


@router.get('/api/export',responses={200:{'content':{'text/csv':{},'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet':{}}}})
def download(request:Request,dataset:Literal['materials','normalized','matches','conflicts','unified','mappings','audit'],
             format:Literal['csv','xlsx']='csv',run_id:int|None=Query(None,gt=0,le=2**63-1)):
    content,media,filename=perform(build_export,request.app.state.db_path,dataset,format,run_id)
    return Response(content,media_type=media,headers={'Content-Disposition':f'attachment; filename="{filename}"','X-Content-Type-Options':'nosniff'})
