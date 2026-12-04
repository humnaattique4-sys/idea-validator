"""GitHub REST Search API scout routed exclusively through M5."""

from __future__ import annotations

import logging
from typing import Any

from services.scouts.src.clients import M5FetchError, M5ToolsClient
from services.scouts.src.repositories import RawItemStore

logger = logging.getLogger(__name__)

_GITHUB_QUERIES = (
    "topic:developer-tools stars:>50",
    "topic:cli stars:>50",
    "topic:saas stars:>30",
    "topic:ai-agent stars:>50",
    "topic:productivity stars:>50",
    "topic:automation stars:>50",
    "topic:devtools stars:>30",
)


async def run_github_scout(
    *,
    tools: M5ToolsClient,
    store: RawItemStore,
    run_id: str,
    target: int = 550,
    since: str | None = None,
) -> tuple[int, int]:
    """Collect GitHub repositories incrementally via M5. Returns (added, dropped)."""
    seen_ids = store.load_seen_ids("github")
    total_added = 0
    total_dropped = 0

    for q_idx, base_q in enumerate(_GITHUB_QUERIES):
        if total_added >= target:
            break
        q = f"{base_q} pushed:>{since}" if since else base_q
        for page in range(1, 5):
            if total_added >= target:
                break
            try:
                resp = await tools.fetch(
                    url="https://api.github.com/search/repositories",
                    run_id=f"{run_id}_gh_{q_idx}_{page}",
                    purpose="scout_github",
                    params={"q": q, "sort": "stars", "order": "desc", "per_page": 50, "page": page},
                    auth_source="github",
                )
            except M5FetchError as exc:
                logger.warning("GitHub scout q=%s page=%d failed: %s", base_q, page, exc)
                break

            data = resp.get("json_data") or {}
            items = data.get("items") if isinstance(data, dict) else None
            if not isinstance(items, list) or not items:
                break

            batch: list[dict[str, Any]] = []
            for repo in items:
                if not isinstance(repo, dict):
                    continue
                rid = str(repo.get("id") or "").strip()
                name = str(repo.get("full_name") or repo.get("name") or "").strip()
                if not rid or not name:
                    continue
                batch.append(
                    {
                        "source": "github",
                        "source_id": f"gh_{rid}",
                        "name": name,
                        "summary": str(repo.get("description") or name),
                        "url": repo.get("html_url") or f"https://github.com/{name}",
                        "topics": repo.get("topics") or [],
                        "stars": repo.get("stargazers_count") or 0,
                        "published_at": str(repo.get("created_at") or "")[:10],
                        "text": f"{name}: {repo.get('description') or ''}".strip(),
                    }
                )
            added, dropped = store.append_items("github", batch, seen_ids)
            total_added += added
            total_dropped += dropped
            logger.info("GitHub q=%d page=%d added=%d dropped=%d (total=%d)", q_idx, page, added, dropped, total_added)

    return total_added, total_dropped
