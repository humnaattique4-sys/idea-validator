"""Coordinator for running one or all M4 scouts with failure isolation."""

from __future__ import annotations

import logging
from typing import Any

from services.scouts.src.clients import M5ToolsClient
from services.scouts.src.repositories import RawItemStore
from services.scouts.src.services.github_scout import run_github_scout
from services.scouts.src.services.hn_scout import run_hn_scout
from services.scouts.src.services.producthunt_scout import run_producthunt_scout

logger = logging.getLogger(__name__)

SCOUT_RUNNERS = {
    "hn": run_hn_scout,
    "github": run_github_scout,
    "producthunt": run_producthunt_scout,
}


async def run_scouts(
    *,
    source: str,
    tools: M5ToolsClient,
    store: RawItemStore,
    run_id: str,
    target_per_source: int = 550,
    since: str | None = None,
) -> dict[str, Any]:
    """Run one or all scouts; source failures are isolated and recorded."""
    sources = list(SCOUT_RUNNERS.keys()) if source == "all" else [source]
    results: dict[str, dict[str, Any]] = {}
    total_added = 0
    total_dropped = 0

    for src in sources:
        runner = SCOUT_RUNNERS.get(src)
        if runner is None:
            raise ValueError(f"Unknown scout source '{src}'. Choose from: {list(SCOUT_RUNNERS)} or 'all'")
        try:
            added, dropped = await runner(
                tools=tools,
                store=store,
                run_id=run_id,
                target=target_per_source,
                since=since,
            )
            store.record_ingestion_run(run_id, src, added, dropped)
            results[src] = {"added": added, "dropped": dropped, "error": None}
            total_added += added
            total_dropped += dropped
        except Exception as exc:
            logger.exception("Scout '%s' failed", src)
            store.record_ingestion_run(run_id, src, 0, 0)
            results[src] = {"added": 0, "dropped": 0, "error": str(exc)}

    return {
        "run_id": run_id,
        "total_added": total_added,
        "total_dropped": total_dropped,
        "sources": results,
    }
