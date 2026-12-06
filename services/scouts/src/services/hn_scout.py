"""Hacker News scout (Show HN & Ask HN via Algolia HN API through M5)."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

from services.scouts.src.clients import M5FetchError, M5ToolsClient
from services.scouts.src.repositories import RawItemStore

logger = logging.getLogger(__name__)

_HN_TAGS = ("show_hn", "ask_hn")


def _parse_since_ts(since: str | None) -> int | None:
    if not since:
        return None
    dt = datetime.fromisoformat(since).replace(tzinfo=UTC)
    return int(dt.timestamp())


async def run_hn_scout(
    *,
    tools: M5ToolsClient,
    store: RawItemStore,
    run_id: str,
    target: int = 550,
    since: str | None = None,
) -> tuple[int, int]:
    """Collect HN items incrementally via M5. Returns (added, dropped)."""
    seen_ids = store.load_seen_ids("hn")
    since_ts = _parse_since_ts(since)
    total_added = 0
    total_dropped = 0

    for tag in _HN_TAGS:
        if total_added >= target:
            break
        for page in range(20):
            if total_added >= target:
                break
            params: dict[str, Any] = {
                "tags": tag,
                "hitsPerPage": 50,
                "page": page,
            }
            if since_ts is not None:
                params["numericFilters"] = f"created_at_i>{since_ts}"
            try:
                resp = await tools.fetch(
                    url="https://hn.algolia.com/api/v1/search_by_date",
                    run_id=f"{run_id}_hn_{tag}_{page}",
                    purpose="scout_hn",
                    params=params,
                )
            except M5FetchError as exc:
                logger.warning("HN scout page %s/%d failed: %s", tag, page, exc)
                break

            data = resp.get("json_data") or {}
            hits = data.get("hits") if isinstance(data, dict) else None
            if not isinstance(hits, list) or not hits:
                break

            batch: list[dict[str, Any]] = []
            for hit in hits:
                if not isinstance(hit, dict):
                    continue
                oid = str(hit.get("objectID") or "").strip()
                title = str(hit.get("title") or "").strip()
                if not oid or not title:
                    continue
                batch.append(
                    {
                        "source": "hackernews",
                        "source_id": f"hn_{oid}",
                        "title": title,
                        "url": hit.get("url") or f"https://news.ycombinator.com/item?id={oid}",
                        "text": hit.get("story_text") or title,
                        "points": hit.get("points") or 0,
                        "num_comments": hit.get("num_comments") or 0,
                        "published_at": str(hit.get("created_at") or "")[:10],
                        "tag": tag,
                    }
                )
            added, dropped = store.append_items("hn", batch, seen_ids)
            total_added += added
            total_dropped += dropped
            logger.info("HN %s page=%d added=%d dropped=%d (total=%d)", tag, page, added, dropped, total_added)

    return total_added, total_dropped
