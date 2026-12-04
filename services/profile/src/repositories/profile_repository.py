"""SQLAlchemy repository for users, profiles, ideas, versions, verdicts, and runs."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from libs.schemas import RunCreateRequest, StudentProfile, Verdict
from services.profile.src.models import (
    DimensionScoreModel,
    IdeaModel,
    IdeaVersionModel,
    ProfileModel,
    RunModel,
    UserModel,
    VerdictModel,
)


def _utcnow() -> datetime:
    return datetime.now(UTC)


class ProfileRepository:
    """Data-access layer for M2 Postgres entities."""

    def ensure_user(self, db: Session, user_id: str, email: str | None = None) -> UserModel:
        user = db.get(UserModel, user_id)
        if user is not None:
            return user
        user = UserModel(
            id=user_id,
            email=email or f"{user_id}@local.invalid",
            password_hash="not-set",
        )
        db.add(user)
        db.flush()
        return user

    def create_user(self, db: Session, user_id: str, email: str, password_hash: str) -> UserModel:
        user = UserModel(id=user_id, email=email, password_hash=password_hash)
        db.add(user)
        db.flush()
        return user

    def get_user_by_email(self, db: Session, email: str) -> UserModel | None:
        stmt = select(UserModel).where(UserModel.email == email)
        return db.scalar(stmt)

    def get_profile(self, db: Session, user_id: str) -> ProfileModel | None:
        return db.get(ProfileModel, user_id)

    def upsert_profile(self, db: Session, profile: StudentProfile) -> ProfileModel:
        self.ensure_user(db, profile.user_id)
        existing = db.get(ProfileModel, profile.user_id)
        if existing is None:
            row = ProfileModel(
                user_id=profile.user_id,
                skills=list(profile.skills),
                hours_per_week=profile.hours_per_week,
                weeks_available=profile.weeks_available,
                team_size=profile.team_size,
                compute=profile.compute,
                goal=profile.goal,
                interests=list(profile.interests),
                profile_version=1,
            )
            db.add(row)
            db.flush()
            return row

        existing.skills = list(profile.skills)
        existing.hours_per_week = profile.hours_per_week
        existing.weeks_available = profile.weeks_available
        existing.team_size = profile.team_size
        existing.compute = profile.compute
        existing.goal = profile.goal
        existing.interests = list(profile.interests)
        existing.profile_version += 1
        existing.updated_at = _utcnow()
        db.flush()
        return existing

    def create_idea(
        self,
        db: Session,
        *,
        idea_id: str,
        user_id: str,
        title: str,
        text: str,
        source: str = "own",
    ) -> tuple[IdeaModel, IdeaVersionModel]:
        self.ensure_user(db, user_id)
        idea = db.get(IdeaModel, idea_id)
        if idea is None:
            idea = IdeaModel(id=idea_id, user_id=user_id, title=title, source=source)
            db.add(idea)
            db.flush()
            next_version = 1
        else:
            existing_versions = db.scalars(
                select(IdeaVersionModel).where(IdeaVersionModel.idea_id == idea_id)
            ).all()
            next_version = max((v.version for v in existing_versions), default=0) + 1

        ver = IdeaVersionModel(
            id=f"{idea_id}_v{next_version}",
            idea_id=idea_id,
            version=next_version,
            text=text,
        )
        db.add(ver)
        db.flush()
        return idea, ver

    def list_ideas(self, db: Session, user_id: str | None = None) -> list[IdeaModel]:
        stmt = select(IdeaModel).order_by(IdeaModel.created_at.desc())
        if user_id is not None:
            stmt = stmt.where(IdeaModel.user_id == user_id)
        return list(db.scalars(stmt).all())

    def get_idea(self, db: Session, idea_id: str) -> IdeaModel | None:
        return db.get(IdeaModel, idea_id)

    def list_idea_versions(self, db: Session, idea_id: str) -> list[IdeaVersionModel]:
        stmt = (
            select(IdeaVersionModel)
            .where(IdeaVersionModel.idea_id == idea_id)
            .order_by(IdeaVersionModel.version.asc())
        )
        return list(db.scalars(stmt).all())

    def create_run(self, db: Session, payload: RunCreateRequest) -> RunModel:
        self.ensure_user(db, payload.user_id)
        now = _utcnow()
        run = RunModel(
            run_id=payload.run_id,
            user_id=payload.user_id,
            kind=payload.kind,
            status="queued",
            idea_id=payload.idea_id,
            profile_version=payload.profile_version,
            rubric_version="r1",
            cost_usd=0.0,
            latency_ms=0.0,
            created_at=now,
            updated_at=now,
        )
        db.add(run)
        db.flush()
        return run

    def get_run(self, db: Session, run_id: str) -> RunModel | None:
        return db.get(RunModel, run_id)

    def update_run(
        self,
        db: Session,
        run_id: str,
        *,
        status: str | None = None,
        idea_id: str | None = None,
        cost_usd: float | None = None,
        latency_ms: float | None = None,
        error: str | None = None,
    ) -> RunModel | None:
        run = db.get(RunModel, run_id)
        if run is None:
            return None
        if status is not None:
            run.status = status
        if idea_id is not None:
            run.idea_id = idea_id
        if cost_usd is not None:
            run.cost_usd = cost_usd
        if latency_ms is not None:
            run.latency_ms = latency_ms
        if error is not None:
            run.error = error
        run.updated_at = _utcnow()
        db.flush()
        return run

    def save_verdict(
        self,
        db: Session,
        *,
        verdict: Verdict,
        user_id: str,
        profile_version: int,
        rubric_version: str,
        idea_title: str = "",
        idea_text: str = "",
    ) -> VerdictModel:
        self.ensure_user(db, user_id)
        idea = db.get(IdeaModel, verdict.idea_id)
        if idea is None:
            idea = IdeaModel(
                id=verdict.idea_id,
                user_id=user_id,
                title=idea_title or verdict.idea_id,
                source="own",
            )
            db.add(idea)
            db.flush()

        version_id = f"{verdict.idea_id}_v{verdict.version}"
        idea_ver = db.get(IdeaVersionModel, version_id)
        if idea_ver is None:
            idea_ver = IdeaVersionModel(
                id=version_id,
                idea_id=verdict.idea_id,
                version=verdict.version,
                text=idea_text or idea.title,
            )
            db.add(idea_ver)
            db.flush()

        verdict_id = f"v_{uuid.uuid4().hex[:8]}"
        v_row = VerdictModel(
            id=verdict_id,
            idea_id=verdict.idea_id,
            version_id=version_id,
            version=verdict.version,
            run_id=verdict.run_id,
            verdict=verdict.verdict,
            score=verdict.score,
            confidence=verdict.confidence,
            profile_version=profile_version,
            rubric_version=rubric_version,
            payload_json=verdict.model_dump(mode="json"),
        )
        db.add(v_row)
        db.flush()

        for dim_score in verdict.scores:
            ds_row = DimensionScoreModel(
                id=f"ds_{uuid.uuid4().hex[:8]}",
                verdict_id=verdict_id,
                dimension=dim_score.dimension.value,
                score=dim_score.score,
                confidence=dim_score.confidence,
                evidence_ids=list(dim_score.evidence_ids),
                payload_json=dim_score.model_dump(mode="json"),
            )
            db.add(ds_row)
        db.flush()
        return v_row

    def get_verdict(
        self,
        db: Session,
        *,
        idea_id: str,
        version: int | None = None,
        profile_version: int | None = None,
        rubric_version: str | None = None,
    ) -> VerdictModel | None:
        stmt = select(VerdictModel).where(VerdictModel.idea_id == idea_id)
        if version is not None:
            stmt = stmt.where(VerdictModel.version == version)
        if profile_version is not None:
            stmt = stmt.where(VerdictModel.profile_version == profile_version)
        if rubric_version is not None:
            stmt = stmt.where(VerdictModel.rubric_version == rubric_version)
        stmt = stmt.order_by(VerdictModel.version.desc(), VerdictModel.created_at.desc())
        return db.scalar(stmt)

    def list_verdicts_for_idea(self, db: Session, idea_id: str) -> list[VerdictModel]:
        stmt = (
            select(VerdictModel)
            .where(VerdictModel.idea_id == idea_id)
            .order_by(VerdictModel.version.asc(), VerdictModel.created_at.asc())
        )
        return list(db.scalars(stmt).all())

    def get_latest_verdict_summary(self, db: Session, idea_id: str) -> dict[str, Any] | None:
        v = self.get_verdict(db, idea_id=idea_id)
        if v is None:
            return None
        return {
            "verdict_id": v.id,
            "version": v.version,
            "verdict": v.verdict,
            "score": v.score,
            "confidence": v.confidence,
            "created_at": v.created_at.isoformat(),
        }
