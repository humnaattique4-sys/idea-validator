"""Incremental raw JSONL storage and ingestion_runs DB recorder."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sqlalchemy import DateTime, Integer, String, create_engine
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

logger = logging.getLogger(__name__)


class Base(DeclarativeBase):
    """Base ORM for M4 ingestion_runs."""


class IngestionRunRow(Base):
    """Records added/dropped counts per scout run (`ingestion_runs` in Guide Figure 1)."""

    __tablename__ = "ingestion_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    source: Mapped[str] = mapped_column(String(32), nullable=False)
    added: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    dropped: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )


class RawItemStore:
    """Appends raw items incrementally to data/raw/<source>/items.jsonl with ID dedupe."""

    def __init__(self, base_dir: Path, database_url: str = "") -> None:
        self._base_dir = base_dir
        self._database_url = database_url
        self._session_factory: sessionmaker[Session] | None = None
        if database_url:
            connect_args: dict[str, object] = {}
            if database_url.startswith("sqlite"):
                connect_args["check_same_thread"] = False
            engine = create_engine(database_url, pool_pre_ping=True, connect_args=connect_args)
            Base.metadata.create_all(engine)
            self._session_factory = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def source_file(self, source: str) -> Path:
        folder = self._base_dir / source
        folder.mkdir(parents=True, exist_ok=True)
        return folder / "items.jsonl"

    def load_seen_ids(self, source: str) -> set[str]:
        path = self.source_file(source)
        if not path.exists():
            return set()
        seen: set[str] = set()
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
                item_id = obj.get("source_id")
                if item_id:
                    seen.add(str(item_id))
            except json.JSONDecodeError:
                continue
        return seen

    def append_items(
        self, source: str, items: list[dict[str, Any]], seen_ids: set[str]
    ) -> tuple[int, int]:
        """Append unseen items immediately to disk and flush. Returns (added, dropped)."""
        path = self.source_file(source)
        added = 0
        dropped = 0
        with path.open("a", encoding="utf-8") as fh:
            for item in items:
                sid = str(item.get("source_id") or "")
                if not sid or sid in seen_ids:
                    dropped += 1
                    continue
                seen_ids.add(sid)
                fh.write(json.dumps(item, ensure_ascii=False) + "\n")
                added += 1
            fh.flush()
        return added, dropped

    def record_ingestion_run(self, run_id: str, source: str, added: int, dropped: int) -> None:
        if self._session_factory is None:
            return
        try:
            with self._session_factory() as db:
                db.add(
                    IngestionRunRow(
                        run_id=run_id,
                        source=source,
                        added=added,
                        dropped=dropped,
                    )
                )
                db.commit()
        except SQLAlchemyError as exc:
            logger.warning("Failed to record ingestion_runs for %s/%s: %s", run_id, source, exc)
