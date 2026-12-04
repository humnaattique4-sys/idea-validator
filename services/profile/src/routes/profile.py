"""HTTP routes for M2 Profile, Ideas, Runs, and Verdicts."""

from __future__ import annotations

from collections.abc import Generator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session, sessionmaker

from libs.schemas import (
    RunCreateRequest,
    RunRecord,
    RunStatus,
    StoredVerdictRecord,
    StudentProfile,
    Verdict,
)
from services.profile.src.db import session_scope
from services.profile.src.routes.health import get_session_factory
from services.profile.src.services import ProfileService

router = APIRouter(tags=["profile"])


def get_profile_service() -> ProfileService:
    """Dependency overridden at FastAPI app creation."""
    raise RuntimeError("ProfileService not configured")


def get_db(
    factory: Annotated[sessionmaker[Session], Depends(get_session_factory)],
) -> Generator[Session, None, None]:
    yield from session_scope(factory)


class IdeaCreatePayload(BaseModel):
    """Request body for POST /ideas."""

    model_config = ConfigDict(extra="forbid")

    idea_id: str = Field(min_length=1)
    user_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    text: str = Field(min_length=1)
    source: str = Field(default="own", min_length=1)


class RunUpdatePayload(BaseModel):
    """Request body for PATCH /runs/{run_id}."""

    model_config = ConfigDict(extra="forbid")

    status: RunStatus | None = None
    idea_id: str | None = None
    cost_usd: float | None = Field(default=None, ge=0.0)
    latency_ms: float | None = Field(default=None, ge=0.0)
    error: str | None = None


class SaveVerdictPayload(BaseModel):
    """Request body for POST /verdicts."""

    model_config = ConfigDict(extra="forbid")

    verdict: Verdict
    user_id: str = Field(min_length=1)
    profile_version: int = Field(default=1, ge=1)
    rubric_version: str = Field(default="r1", min_length=1)
    idea_title: str = ""
    idea_text: str = ""


@router.get("/profile/{user_id}")
def read_profile(
    user_id: str,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
) -> dict[str, Any]:
    res = service.get_profile(db, user_id)
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Profile not found")
    return res


@router.put("/profile/{user_id}")
def upsert_profile(
    user_id: str,
    payload: StudentProfile,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
) -> dict[str, Any]:
    if payload.user_id != user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Path user_id must match payload user_id",
        )
    return service.upsert_profile(db, payload)


@router.post("/ideas", status_code=status.HTTP_201_CREATED)
def create_idea(
    payload: IdeaCreatePayload,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
) -> dict[str, Any]:
    return service.create_idea(
        db,
        idea_id=payload.idea_id,
        user_id=payload.user_id,
        title=payload.title,
        text=payload.text,
        source=payload.source,
    )


@router.get("/ideas")
def list_ideas(
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
    user_id: str | None = Query(default=None),
) -> dict[str, Any]:
    return {"ideas": service.list_ideas(db, user_id=user_id)}


@router.get("/ideas/{idea_id}/versions")
def get_idea_versions(
    idea_id: str,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
) -> dict[str, Any]:
    res = service.get_idea_versions(db, idea_id)
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Idea not found")
    return res


@router.get("/compare")
def compare_ideas(
    left: Annotated[str, Query(min_length=1)],
    right: Annotated[str, Query(min_length=1)],
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
) -> dict[str, Any]:
    res = service.compare_ideas(db, left, right)
    if res is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Verdict not found for one or both ideas",
        )
    return res


@router.post("/runs", response_model=RunRecord, status_code=status.HTTP_201_CREATED)
def create_run(
    payload: RunCreateRequest,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
) -> RunRecord:
    return service.create_run(db, payload)


@router.get("/runs/{run_id}", response_model=RunRecord)
def get_run(
    run_id: str,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
) -> RunRecord:
    res = service.get_run(db, run_id)
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    return res


@router.patch("/runs/{run_id}", response_model=RunRecord)
def update_run(
    run_id: str,
    payload: RunUpdatePayload,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
) -> RunRecord:
    res = service.update_run(
        db,
        run_id,
        status=payload.status,
        idea_id=payload.idea_id,
        cost_usd=payload.cost_usd,
        latency_ms=payload.latency_ms,
        error=payload.error,
    )
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Run not found")
    return res


@router.post("/verdicts", response_model=StoredVerdictRecord, status_code=status.HTTP_201_CREATED)
def save_verdict(
    payload: SaveVerdictPayload,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
) -> StoredVerdictRecord:
    return service.save_verdict(
        db,
        verdict=payload.verdict,
        user_id=payload.user_id,
        profile_version=payload.profile_version,
        rubric_version=payload.rubric_version,
        idea_title=payload.idea_title,
        idea_text=payload.idea_text,
    )


@router.get("/verdicts/{idea_id}", response_model=StoredVerdictRecord)
def get_verdict(
    idea_id: str,
    db: Annotated[Session, Depends(get_db)],
    service: Annotated[ProfileService, Depends(get_profile_service)],
    version: int = Query(default=1, ge=1),
    profile_version: int = Query(default=1, ge=1),
    rubric_version: str = Query(default="r1", min_length=1),
) -> StoredVerdictRecord:
    res = service.get_verdict(
        db,
        idea_id=idea_id,
        version=version,
        profile_version=profile_version,
        rubric_version=rubric_version,
    )
    if res is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Verdict not found")
    return res
