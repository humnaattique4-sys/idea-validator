# ADR 008: Server-Sent Events (SSE) Streaming via API Gateway

- **Date:** 2026-12-06
- **Status:** Accepted
- **Owners:** Member 2 (M1 Gateway, M1 UI)

## Context
Validation runs (`POST /validate`) execute multiple upstream stages (M6 retrieval, M7 analyst, M9/M10 scoring, M11 verdict, M12 critic) that take several seconds. The React UI needs live stage progress and trace updates without aggressive polling.

## Decision
Stream live run events from M3 (`GET /runs/{run_id}/events`) through M1 Gateway (`GET /runs/{run_id}/events`) using `text/event-stream` (SSE) and `EventSource` in the browser, keeping Gateway timeouts configured for long-lived streams.

## Alternatives Considered
- **Short-interval HTTP polling (`GET /runs/{id}`):** Higher request volume and coarser progress granularity.
- **WebSockets:** Bi-directional protocol overhead is unnecessary since run progress is strictly server-to-client.

## Consequences
- Simple browser integration via native `EventSource` / streaming `fetch`.
- Gateway and nginx proxies must disable response buffering (`X-Accel-Buffering: no`) and allow >60s upstream timeouts for real hosted LLM calls.
