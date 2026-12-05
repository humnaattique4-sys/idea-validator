"""Business logic for M2 Profile, Session, and Cache."""

from __future__ import annotations

import logging
from typing import Any

from redis.exceptions import RedisError
from sqlalchemy.orm import Session

from libs.schemas import (
    RunCreateRequest,
    RunRecord,
    RunStatus,
    StoredVerdictRecord,
    StudentProfile,
    Verdict,
)
from services.profile.src.repositories import CacheProtocol, ProfileRepository
from services.profile.src.repositories.cache_repository import verdict_cache_key

logger = logging.getLogger(__name__)


class ProfileService:
    """Service layer coordinating Postgres persistence and Redis verdict caching."""

    def __init__(
        self,
        repo: ProfileRepository,
        cache: CacheProtocol,
        cache_ttl_seconds: int = 3600,
    ) -> None:
        self._repo = repo
        self._cache = cache
        self._ttl = cache_ttl_seconds

    def get_profile(self, db: Session, user_id: str) -> dict[str, Any] | None:
        row = self._repo.get_profile(db, user_id)
        if row is None:
            return None
        profile = StudentProfile(
            user_id=row.user_id,
            skills=list(row.skills),
            hours_per_week=row.hours_per_week,
            weeks_available=row.weeks_available,
            team_size=row.team_size,
            compute=row.compute,  # type: ignore[arg-type]
            goal=row.goal,  # type: ignore[arg-type]
            interests=list(row.interests),
        )
        return {
            **profile.model_dump(mode="json"),
            "profile_version": row.profile_version,
            "updated_at": row.updated_at.isoformat(),
        }

    def upsert_profile(self, db: Session, profile: StudentProfile) -> dict[str, Any]:
        row = self._repo.upsert_profile(db, profile)
        return {
            **profile.model_dump(mode="json"),
            "profile_version": row.profile_version,
            "updated_at": row.updated_at.isoformat(),
        }

    def create_idea(
        self,
        db: Session,
        *,
        idea_id: str,
        user_id: str,
        title: str,
        text: str,
        source: str = "own",
    ) -> dict[str, Any]:
        idea, ver = self._repo.create_idea(
            db, idea_id=idea_id, user_id=user_id, title=title, text=text, source=source
        )
        return {
            "idea_id": idea.id,
            "user_id": idea.user_id,
            "title": idea.title,
            "source": idea.source,
            "version": ver.version,
            "version_id": ver.id,
            "text": ver.text,
            "created_at": ver.created_at.isoformat(),
        }

    def list_ideas(self, db: Session, user_id: str | None = None) -> list[dict[str, Any]]:
        ideas = self._repo.list_ideas(db, user_id=user_id)
        result: list[dict[str, Any]] = []
        for idea in ideas:
            summary = self._repo.get_latest_verdict_summary(db, idea.id)
            result.append(
                {
                    "idea_id": idea.id,
                    "user_id": idea.user_id,
                    "title": idea.title,
                    "source": idea.source,
                    "created_at": idea.created_at.isoformat(),
                    "latest_verdict": summary,
                }
            )
        return result

    def get_idea_versions(self, db: Session, idea_id: str) -> dict[str, Any] | None:
        idea = self._repo.get_idea(db, idea_id)
        if idea is None:
            return None
        versions = self._repo.list_idea_versions(db, idea_id)
        verdicts = {v.version: v for v in self._repo.list_verdicts_for_idea(db, idea_id)}
        items: list[dict[str, Any]] = []
        for ver in versions:
            v_row = verdicts.get(ver.version)
            items.append(
                {
                    "version": ver.version,
                    "version_id": ver.id,
                    "text": ver.text,
                    "created_at": ver.created_at.isoformat(),
                    "verdict": v_row.verdict if v_row else None,
                    "score": v_row.score if v_row else None,
                    "confidence": v_row.confidence if v_row else None,
                }
            )
        return {
            "idea_id": idea.id,
            "title": idea.title,
            "source": idea.source,
            "versions": items,
        }

    def compare_ideas(
        self, db: Session, left_idea_id: str, right_idea_id: str
    ) -> dict[str, Any] | None:
        left_v = self._repo.get_verdict(db, idea_id=left_idea_id)
        right_v = self._repo.get_verdict(db, idea_id=right_idea_id)
        if left_v is None or right_v is None:
            return None
        return {
            "left": left_v.payload_json,
            "right": right_v.payload_json,
        }

    def create_run(self, db: Session, payload: RunCreateRequest) -> RunRecord:
        row = self._repo.create_run(db, payload)
        return self._to_run_record(row)

    def get_run(self, db: Session, run_id: str) -> RunRecord | None:
        row = self._repo.get_run(db, run_id)
        if row is None:
            return None
        return self._to_run_record(row)

    def update_run(
        self,
        db: Session,
        run_id: str,
        *,
        status: RunStatus | None = None,
        idea_id: str | None = None,
        cost_usd: float | None = None,
        latency_ms: float | None = None,
        error: str | None = None,
    ) -> RunRecord | None:
        row = self._repo.update_run(
            db,
            run_id,
            status=status,
            idea_id=idea_id,
            cost_usd=cost_usd,
            latency_ms=latency_ms,
            error=error,
        )
        if row is None:
            return None
        return self._to_run_record(row)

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
    ) -> StoredVerdictRecord:
        row = self._repo.save_verdict(
            db,
            verdict=verdict,
            user_id=user_id,
            profile_version=profile_version,
            rubric_version=rubric_version,
            idea_title=idea_title,
            idea_text=idea_text,
        )
        record = StoredVerdictRecord(
            verdict_id=row.id,
            idea_id=row.idea_id,
            version=row.version,
            run_id=row.run_id,
            profile_version=row.profile_version,
            rubric_version=row.rubric_version,
            verdict=verdict,
            cache_hit=False,
            created_at=row.created_at.isoformat(),
        )
        key = verdict_cache_key(
            row.idea_id, row.version, row.profile_version, row.rubric_version
        )
        self._safe_cache_set(key, record.model_dump(mode="json"))
        return record

    def get_verdict(
        self,
        db: Session,
        *,
        idea_id: str,
        version: int = 1,
        profile_version: int = 1,
        rubric_version: str = "r1",
    ) -> StoredVerdictRecord | None:
        key = verdict_cache_key(idea_id, version, profile_version, rubric_version)
        cached = self._safe_cache_get(key)
        if cached is not None:
            cached["cache_hit"] = True
            return StoredVerdictRecord.model_validate(cached)

        row = self._repo.get_verdict(
            db,
            idea_id=idea_id,
            version=version,
            profile_version=profile_version,
            rubric_version=rubric_version,
        )
        if row is None:
            return None
        record = StoredVerdictRecord(
            verdict_id=row.id,
            idea_id=row.idea_id,
            version=row.version,
            run_id=row.run_id,
            profile_version=row.profile_version,
            rubric_version=row.rubric_version,
            verdict=Verdict.model_validate(row.payload_json),
            cache_hit=False,
            created_at=row.created_at.isoformat(),
        )
        self._safe_cache_set(key, record.model_dump(mode="json"))
        return record

    def _safe_cache_get(self, key: str) -> dict[str, Any] | None:
        try:
            return self._cache.get_json(key)
        except (RedisError, OSError, ValueError) as exc:
            logger.warning("Cache get failed for %s: %s", key, exc)
            return None

    def _safe_cache_set(self, key: str, value: dict[str, Any]) -> None:
        try:
            self._cache.set_json(key, value, self._ttl)
        except (RedisError, OSError, TypeError) as exc:
            logger.warning("Cache set failed for %s: %s", key, exc)

    @staticmethod
    def _to_run_record(row: Any) -> RunRecord:
        return RunRecord(
            run_id=row.run_id,
            user_id=row.user_id,
            kind=row.kind,
            status=row.status,
            idea_id=row.idea_id,
            profile_version=row.profile_version,
            rubric_version=row.rubric_version,
            cost_usd=row.cost_usd,
            latency_ms=row.latency_ms,
            created_at=row.created_at.isoformat(),
            updated_at=row.updated_at.isoformat(),
            error=row.error,
        )
