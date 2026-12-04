"""Product Hunt API v2 GraphQL scout routed exclusively through M5."""

from __future__ import annotations

import logging
from typing import Any

from services.scouts.src.clients import M5FetchError, M5ToolsClient
from services.scouts.src.repositories import RawItemStore

logger = logging.getLogger(__name__)

_PH_QUERY = """
query($first: Int!, $after: String) {
  posts(first: $first, after: $after, order: VOTES) {
    pageInfo {
      hasNextPage
      endCursor
    }
    edges {
      node {
        id
        name
        tagline
        description
        url
        votesCount
        createdAt
        topics(first: 5) {
          edges {
            node {
              name
            }
          }
        }
      }
    }
  }
}
""".strip()


async def run_producthunt_scout(
    *,
    tools: M5ToolsClient,
    store: RawItemStore,
    run_id: str,
    target: int = 550,
    since: str | None = None,
) -> tuple[int, int]:
    """Collect Product Hunt posts incrementally via M5. Returns (added, dropped)."""
    _ = since
    seen_ids = store.load_seen_ids("producthunt")
    total_added = 0
    total_dropped = 0
    cursor: str | None = None

    for page in range(35):
        if total_added >= target:
            break
        try:
            resp = await tools.fetch(
                url="https://api.producthunt.com/v2/api/graphql",
                run_id=f"{run_id}_ph_{page}",
                purpose="scout_producthunt",
                method="POST",
                json_body={"query": _PH_QUERY, "variables": {"first": 20, "after": cursor}},
                auth_source="producthunt",
            )
        except M5FetchError as exc:
            logger.warning("Product Hunt scout page=%d failed: %s", page, exc)
            break

        data = resp.get("json_data") or {}
        posts = ((data.get("data") or {}).get("posts") or {}) if isinstance(data, dict) else {}
        edges = posts.get("edges") if isinstance(posts, dict) else None
        if not isinstance(edges, list) or not edges:
            break

        batch: list[dict[str, Any]] = []
        for edge in edges:
            node = edge.get("node") if isinstance(edge, dict) else None
            if not isinstance(node, dict):
                continue
            pid = str(node.get("id") or "").strip()
            name = str(node.get("name") or "").strip()
            if not pid or not name:
                continue
            topic_edges = ((node.get("topics") or {}).get("edges") or [])
            topics = [
                str(te["node"]["name"]).lower()
                for te in topic_edges
                if isinstance(te, dict) and isinstance(te.get("node"), dict) and te["node"].get("name")
            ]
            tagline = str(node.get("tagline") or name)
            desc = str(node.get("description") or tagline)
            batch.append(
                {
                    "source": "producthunt",
                    "source_id": f"ph_{pid}",
                    "name": name,
                    "summary": tagline,
                    "url": node.get("url") or "https://www.producthunt.com",
                    "topics": topics,
                    "votes": node.get("votesCount") or 0,
                    "published_at": str(node.get("createdAt") or "")[:10],
                    "text": f"{name} - {tagline}. {desc}".strip(),
                }
            )
        added, dropped = store.append_items("producthunt", batch, seen_ids)
        total_added += added
        total_dropped += dropped
        logger.info("ProductHunt page=%d added=%d dropped=%d (total=%d)", page, added, dropped, total_added)

        page_info = posts.get("pageInfo") or {}
        if not page_info.get("hasNextPage") or not page_info.get("endCursor"):
            break
        cursor = str(page_info["endCursor"])

    return total_added, total_dropped
