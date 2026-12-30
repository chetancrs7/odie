"""Saved analyses: list, read, share and delete."""

import hmac
from typing import Annotated, Any
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.schemas import AnalysisListResponse, AnalysisOut, ShareResponse
from app.core.auth import CurrentPrincipal, CurrentUser, Principal
from app.core.errors import forbidden, not_found
from app.db.models import Analysis
from app.db.session import get_db
from app.services import catalog

router = APIRouter(prefix="/analyses", tags=["analyses"])

Db = Annotated[Session, Depends(get_db)]


def _get_analysis(db: Session, analysis_id: UUID) -> Analysis:
    analysis = db.get(Analysis, analysis_id)
    if analysis is None:
        raise not_found("Analysis not found")
    return analysis


def _get_own_analysis(db: Session, analysis_id: UUID, principal: Principal) -> Analysis:
    analysis = _get_analysis(db, analysis_id)
    if analysis.user_id != principal.subject:
        raise forbidden()
    return analysis


def _is_shared_with(analysis: Analysis, share_token: str | None) -> bool:
    if not share_token or not analysis.share_token:
        return False
    return hmac.compare_digest(share_token.encode(), analysis.share_token.encode())


@router.get("", response_model=AnalysisListResponse)
def list_analyses(
    principal: CurrentPrincipal,
    db: Db,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:
    """List the caller's analyses, newest first."""
    items, total = catalog.list_analyses(db, principal.subject, limit=limit, offset=offset)
    return {"items": items, "total": total}


@router.get("/share/{share_token}", response_model=AnalysisOut)
def get_shared_analysis(share_token: str, db: Db) -> dict[str, Any]:
    """Return a shared analysis. Works without signing in."""
    analysis = db.scalar(select(Analysis).where(Analysis.share_token == share_token))
    if analysis is None:
        raise not_found("Analysis not found")
    return catalog.describe_shared_analysis(db, analysis)


@router.get("/{analysis_id}", response_model=AnalysisOut)
def get_analysis(
    analysis_id: UUID, principal: CurrentPrincipal, db: Db, share_token: str | None = None
) -> dict[str, Any]:
    """Return an analysis to its owner, or to anyone with its share token."""
    analysis = _get_analysis(db, analysis_id)
    if analysis.user_id == principal.subject:
        return catalog.describe_analysis(db, analysis)
    if not _is_shared_with(analysis, share_token):
        raise forbidden()
    return catalog.describe_shared_analysis(db, analysis)


@router.post("/{analysis_id}/share")
def rotate_share_token(analysis_id: UUID, user: CurrentUser, db: Db) -> ShareResponse:
    """Create a new share link. The old one stops working."""
    analysis = _get_own_analysis(db, analysis_id, user)
    token = uuid4().hex
    analysis.share_token = token
    db.commit()
    return ShareResponse(share_token=token, share_path=f"/api/v1/analyses/share/{token}")


@router.delete("/{analysis_id}", status_code=204)
def delete_analysis(analysis_id: UUID, user: CurrentUser, db: Db) -> None:
    """Delete an analysis. The database also deletes the bet and the claim that belong to it."""
    db.delete(_get_own_analysis(db, analysis_id, user))
    db.commit()
