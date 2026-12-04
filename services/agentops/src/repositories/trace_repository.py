"""JSONL volume + Postgres traces_index repository for M13."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import DateTime, Float, String, create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from libs.schemas import TraceRecord


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    """Base for M13 ORM models."""


class TraceIndexRow(Base):
    """Mirrors `traces_index` table created by M2 Alembic migration."""

    __tablename__ = "traces_index"

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    cost_usd: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    latency_ms: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    status: Mapped[str] = mapped_column(String(32), default="running", nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=_utcnow, onupdate=_utcnow
    )


def build_engine(database_url: str) -> Engine:
    """Create SQLAlchemy engine for Postgres or SQLite."""
    connect_args: dict[str, object] = {}
    if database_url.startswith("sqlite"):
        connect_args["check_same_thread"] = False
    return create_engine(database_url, pool_pre_ping=True, connect_args=connect_args)


class TraceRepository:
    """Persists trace records to JSONL files and upserts `traces_index`."""

    def __init__(self, traces_dir: Path, engine: Engine) -> None:
        self._traces_dir = traces_dir
        self._engine = engine
        self._session_factory: sessionmaker[Session] = sessionmaker(
            bind=engine, autoflush=False, autocommit=False, expire_on_commit=False
        )

    def ensure_storage_ready(self) -> None:
        self._traces_dir.mkdir(parents=True, exist_ok=True)
        probe = self._traces_dir / ".ready_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        with self._engine.connect() as conn:
            conn.execute(text("SELECT 1"))

    def trace_path(self, run_id: str) -> Path:
        safe_id = "".join(ch for ch in run_id if ch.isalnum() or ch in ("-", "_"))
        return self._traces_dir / f"{safe_id}.jsonl"

    def append_trace(self, record: TraceRecord) -> None:
        self._traces_dir.mkdir(parents=True, exist_ok=True)
        path = self.trace_path(record.run_id)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(record.model_dump_json() + "\n")

        records = self.read_traces(record.run_id)
        total_cost = sum(r.cost_usd for r in records)
        total_latency = sum(r.latency_ms for r in records)
        has_error = any(r.error for r in records)
        status = "failed" if has_error else "running"

        with self._session_factory() as db:
            row = db.get(TraceIndexRow, record.run_id)
            if row is None:
                row = TraceIndexRow(
                    run_id=record.run_id,
                    cost_usd=total_cost,
                    latency_ms=total_latency,
                    status=status,
                    updated_at=_utcnow(),
                )
                db.add(row)
            else:
                row.cost_usd = total_cost
                row.latency_ms = total_latency
                row.status = status
                row.updated_at = _utcnow()
            db.commit()

    def read_traces(self, run_id: str) -> list[TraceRecord]:
        path = self.trace_path(run_id)
        if not path.exists():
            return []
        lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        return [TraceRecord.model_validate_json(ln) for ln in lines]

    def list_all_traces(self) -> list[TraceRecord]:
        if not self._traces_dir.exists():
            return []
        all_records: list[TraceRecord] = []
        for path in sorted(self._traces_dir.glob("*.jsonl")):
            lines = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
            all_records.extend(TraceRecord.model_validate_json(ln) for ln in lines)
        return all_records
