"""Unit tests for M13 AgenticOps, replay CLI, and AsyncTraceClient."""

from __future__ import annotations

import asyncio
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from libs.schemas import TraceRecord
from libs.trace_client import AsyncTraceClient
from services.agentops.src.config import AgentOpsSettings, BudgetCaps
from services.agentops.src.main import create_app
from services.agentops.src.replay import replay_run
from services.agentops.src.repositories import Base, build_engine


def _make_client(tmp_path: Path) -> tuple[TestClient, Path]:
    db_path = tmp_path / "agentops.db"
    traces_dir = tmp_path / "traces"
    prompts_dir = tmp_path / "prompts"
    rubrics_dir = tmp_path / "rubrics"
    prompts_dir.mkdir(parents=True, exist_ok=True)
    rubrics_dir.mkdir(parents=True, exist_ok=True)
    (prompts_dir / "ideator.v1.yaml").write_text("agent: ideator\nversion: 1\n", encoding="utf-8")
    (rubrics_dir / "demand_pain.v1.yaml").write_text(
        "dimension: demand_pain\nversion: 1\n", encoding="utf-8"
    )

    engine = build_engine(f"sqlite:///{db_path}")
    Base.metadata.create_all(engine)
    settings = AgentOpsSettings(
        database_url=f"sqlite:///{db_path}",
        traces_dir=traces_dir,
        prompts_dir=prompts_dir,
        rubrics_dir=rubrics_dir,
        budgets=BudgetCaps(max_cost_usd=0.50, max_steps=10, max_tokens=5000, max_pages=5),
    )
    return TestClient(create_app(settings, engine=engine)), traces_dir


def _sample_trace(step_id: int = 1, *, tool: str | None = "search_kb") -> TraceRecord:
    return TraceRecord(
        run_id="run_90",
        step_id=step_id,
        parent_step=None,
        agent="demand_scorer",
        kind="tool_call" if tool else "llm_call",
        tool=tool,
        input={"query": "export"},
        output={"hits": 3},
        tokens_in=500,
        tokens_out=100,
        cost_usd=0.02,
        latency_ms=120.0,
        retries=0,
        model="scorer-lora@v2",
        cache_hit=step_id == 2,
        fallback=step_id == 2,
        error=None,
        ts="2026-12-04T14:00:00Z",
    )


def test_health_ready_trace_budget_registry_metrics_and_replay(tmp_path: Path) -> None:
    client, traces_dir = _make_client(tmp_path)
    assert client.get("/health").status_code == 200
    assert client.get("/ready").status_code == 200

    # Record two trace steps
    r1 = client.post("/trace", json=_sample_trace(1, tool="search_kb").model_dump(mode="json"))
    assert r1.status_code == 201
    r2 = client.post("/trace", json=_sample_trace(2, tool=None).model_dump(mode="json"))
    assert r2.status_code == 201

    # Read run trace
    tr = client.get("/runs/run_90/trace")
    assert tr.status_code == 200
    assert len(tr.json()["records"]) == 2
    assert tr.json()["total_cost_usd"] == 0.04

    # Budget check
    budget = client.get("/budget/run_90")
    assert budget.status_code == 200
    assert budget.json()["spent"]["steps"] == 2
    assert budget.json()["spent"]["tokens"] == 1200
    assert budget.json()["spent"]["pages"] == 1
    assert budget.json()["over_budget"] is False

    # Registry
    reg = client.get("/registry")
    assert reg.status_code == 200
    assert reg.json()["prompts"][0]["version"] == 1
    assert reg.json()["rubrics"][0]["version"] == 1

    # Event counters + Prometheus metrics
    assert client.post("/events/metric", json={"approvals": 1, "blocked_injections": 2}).status_code == 202
    metrics = client.get("/metrics").text
    assert "agentops_cost_per_verdict_usd" in metrics
    assert "agentops_cache_hit_rate 0.5000" in metrics
    assert "agentops_fallbacks_total 1" in metrics
    assert "agentops_approvals_total 1" in metrics
    assert "agentops_blocked_injections_total 2" in metrics
    assert 'agentops_agent_latency_ms_avg{agent="demand_scorer"} 120.00' in metrics

    # Replay CLI
    replayed = replay_run("run_90", traces_dir=traces_dir)
    assert replayed["steps_replayed"] == 2
    assert replayed["tool_outputs_reused"] == 1


def test_async_trace_client_swallows_errors() -> None:
    def failing_handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    client = AsyncTraceClient(
        "http://agentops:8000",
        timeout_s=0.5,
        transport=httpx.MockTransport(failing_handler),
    )
    ok = asyncio.run(client.emit(_sample_trace(1)))
    assert ok is False

    def ok_handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(201, json={"status": "recorded", "run_id": "run_90", "step_id": 1})

    ok_client = AsyncTraceClient(
        "http://agentops:8000",
        timeout_s=0.5,
        transport=httpx.MockTransport(ok_handler),
    )
    assert asyncio.run(ok_client.emit(_sample_trace(1))) is True
