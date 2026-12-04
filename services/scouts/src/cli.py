"""CLI entrypoint for M4 Scout Agents (CronJob and background collection)."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import uuid

from services.scouts.src.clients import M5ToolsClient
from services.scouts.src.config import get_scouts_config
from services.scouts.src.repositories import RawItemStore
from services.scouts.src.services import run_scouts


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    parser = argparse.ArgumentParser(description="Run M4 Scout Agents via M5 /fetch.")
    parser.add_argument(
        "--source",
        default="all",
        choices=["hn", "github", "producthunt", "all"],
        help="Source to scout (or 'all').",
    )
    parser.add_argument("--since", default=None, help="ISO date filter (YYYY-MM-DD).")
    parser.add_argument("--target", type=int, default=550, help="Target items per source.")
    parser.add_argument(
        "--run-id",
        default=f"scout_{uuid.uuid4().hex[:8]}",
        help="Run identifier for M5/M13 and ingestion_runs.",
    )
    args = parser.parse_args(argv)

    cfg = get_scouts_config()
    tools = M5ToolsClient(
        cfg.tools_url,
        timeout_s=cfg.request_timeout_s,
        rate_limit_backoff_s=cfg.rate_limit_backoff_s,
    )
    store = RawItemStore(cfg.raw_data_dir, database_url=cfg.database_url)
    summary = asyncio.run(
        run_scouts(
            source=args.source,
            tools=tools,
            store=store,
            run_id=args.run_id,
            target_per_source=args.target,
            since=args.since,
        )
    )
    print(json.dumps(summary, indent=2), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
