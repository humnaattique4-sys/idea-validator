"""Unit tests for M4 Scout Agents (HN, GitHub, Product Hunt, empty/error cases)."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from services.scouts.src.clients import M5ToolsClient
from services.scouts.src.config import ScoutsConfig
from services.scouts.src.main import create_app
from services.scouts.src.repositories import RawItemStore


def _make_app_client(tmp_path: Path, handler: object) -> tuple[TestClient, Path]:
    raw_dir = tmp_path / "raw"
    db_path = tmp_path / "scouts.db"
    cfg = ScoutsConfig(
        tools_url="http://tools:8000",
        database_url=f"sqlite:///{db_path}",
        raw_data_dir=raw_dir,
        rate_limit_backoff_s=0.01,
    )
    tools = M5ToolsClient(
        cfg.tools_url,
        rate_limit_backoff_s=0.01,
        transport=httpx.MockTransport(handler),  # type: ignore[arg-type]
    )
    store = RawItemStore(raw_dir, database_url=cfg.database_url)
    return TestClient(create_app(cfg, tools_client=tools, store=store)), raw_dir


def test_all_three_scouts_and_dedupe(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        body = json.loads(req.content)
        url = body["url"]
        if "hn.algolia.com" in url:
            page = (body.get("params") or {}).get("page", 0)
            if page == 0:
                return httpx.Response(
                    200,
                    json={
                        "json_data": {
                            "hits": [
                                {"objectID": "101", "title": "Show HN: FastDB", "points": 42}
                            ]
                        }
                    },
                )
            return httpx.Response(200, json={"json_data": {"hits": []}})
        if "api.github.com" in url:
            page = (body.get("params") or {}).get("page", 1)
            if page == 1 and "developer-tools" in (body.get("params") or {}).get("q", ""):
                return httpx.Response(
                    200,
                    json={
                        "json_data": {
                            "items": [
                                {
                                    "id": 202,
                                    "full_name": "acme/cli",
                                    "description": "Fast CLI",
                                    "stargazers_count": 100,
                                }
                            ]
                        }
                    },
                )
            return httpx.Response(200, json={"json_data": {"items": []}})
        if "api.producthunt.com" in url:
            return httpx.Response(
                200,
                json={
                    "json_data": {
                        "data": {
                            "posts": {
                                "pageInfo": {"hasNextPage": False, "endCursor": None},
                                "edges": [
                                    {
                                        "node": {
                                            "id": "303",
                                            "name": "ShipFast",
                                            "tagline": "Deploy in 1 click",
                                            "votesCount": 90,
                                            "topics": {"edges": [{"node": {"name": "DevTools"}}]},
                                        }
                                    }
                                ],
                            }
                        }
                    }
                },
            )
        return httpx.Response(404)

    client, raw_dir = _make_app_client(tmp_path, handler)
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200

    res = client.post("/scout", json={"source": "all", "target": 10, "run_id": "run_t1"})
    assert res.status_code == 200
    data = res.json()
    assert data["total_added"] == 3
    assert (raw_dir / "hn" / "items.jsonl").exists()
    assert (raw_dir / "github" / "items.jsonl").exists()
    assert (raw_dir / "producthunt" / "items.jsonl").exists()

    # Re-run deduplicates instead of duplicating
    res2 = client.post("/scout", json={"source": "hn", "target": 10, "run_id": "run_t2"})
    assert res2.status_code == 200
    assert res2.json()["sources"]["hn"]["added"] == 0
    assert res2.json()["sources"]["hn"]["dropped"] >= 1


def test_empty_source_does_not_crash(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/health":
            return httpx.Response(200)
        return httpx.Response(200, json={"json_data": {"hits": [], "items": []}})

    client, _ = _make_app_client(tmp_path, handler)
    res = client.post("/scout", json={"source": "hn", "target": 10, "run_id": "run_empty"})
    assert res.status_code == 200
    assert res.json()["total_added"] == 0
    assert res.json()["sources"]["hn"]["error"] is None


def test_source_error_does_not_crash(tmp_path: Path) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/health":
            return httpx.Response(200)
        return httpx.Response(502, text="Upstream bad gateway")

    client, _ = _make_app_client(tmp_path, handler)
    res = client.post("/scout", json={"source": "github", "target": 10, "run_id": "run_err"})
    assert res.status_code == 200
    assert res.json()["total_added"] == 0
