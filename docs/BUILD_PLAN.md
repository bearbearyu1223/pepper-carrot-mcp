# pepper-carrot-mcp — Build Plan & Definition of Done

Build order across the whole portfolio: **(A) app endpoint → (B) this MCP server → (C) evaluator.**
This document covers **(B)**. It assumes **(A)** `POST /api/retrieve` is deployed (see the app
repo's ADR `0006-retrieval-endpoint.md`).

## Prerequisites

- [ ] App `POST /api/retrieve` is live on `https://pepper-carrot-ai-flipbook-workshop.fly.dev`
      and returns scored chunks (verify with `curl`).
- [ ] The existing chat SSE endpoint is reachable and streams `token`/`done` frames.

## Steps

### B0 — Project scaffold
- `pyproject.toml` (deps: `fastmcp`, `httpx`, `pydantic`; dev: `pytest`, `mypy`, `ruff`).
- `.env.example`: `PCC_API_BASE_URL`, `PCC_HTTP_TIMEOUT`, `PCC_ASK_TIMEOUT`, `PCC_DEFAULT_EPISODE`, `K_MAX`.
- `config.py`: typed settings (pydantic-settings), `k` clamp bounds, default-episode resolution.

### B1 — Backend adapter (`backend.py`)
- `async def retrieve(...)` → `POST /api/retrieve`, returns parsed JSON.
- `async def ask(...)` → orchestrates `POST /api/sessions` → `PATCH` → `POST .../messages`;
  **SSE consumer** that accumulates `token.text`, captures `done`, raises on `error`.
  Port the frame-parsing logic from the app's `frontend/src/api/client.ts:streamMessage`.
- `async def episodes()`, `async def episode(slug)`, `async def world_graph(slug, page)`.
- Single shared `httpx.AsyncClient`; generous `ask` timeout (generation takes seconds).

### B2 — Tools (`tools.py`)
- `search(...)`: validate `mode=="page" ⇒ position present`; clamp `k`; return ranked chunks.
- `ask(...)`: fresh session per call unless `session_id` passed; default `episode_slug`/
  `current_page`; return `answer` + `retrieved_doc_ids` + `suggestions`.

### B3 — Resources (`resources.py`)
- `episodes://catalog`, `episode://{slug}`, `worldgraph://{slug}/{page}` (proxies).

### B4 — Prompt (`prompts.py`)
- `reading_companion(episode_slug, page)` → primed spoiler-safe user turn.

### B5 — Server wiring (`server.py`)
- `FastMCP("pepper-carrot")`, register tools/resources/prompt, `mcp.run(transport="streamable-http")`.

### B6 — Tests (`tests/test_backend.py`)
- SSE accumulation against a fake transport (multi-`token` then `done`; `error` frame raises).
- `/api/retrieve` response mapping (scores/metadata/text preserved; `mode=page` w/o position errors).

### B7 — Deploy
- `Dockerfile` + `fly.toml`; deploy to independent HTTPS host; set `PCC_API_BASE_URL` secret.
- Smoke: MCP Inspector (or `mcp` client) lists `search`/`ask`/resources/prompt and calls succeed.
- Add `https://<host>/mcp` as a **custom connector in Claude**; run the hero demo.

## Definition of Done — Phase B

- [ ] `uv run mypy src/` clean; `uv run ruff check src/` clean.
- [ ] `uv run pytest` green (SSE accumulation + retrieve mapping).
- [ ] `search` returns ranked chunks with `score` + `metadata` + `text`; `mode=page` without
      a position returns a clear error; `k` is clamped.
- [ ] `ask` returns the **real** accumulated answer plus `retrieved_doc_ids` and `suggestions`;
      a fresh session is created per call by default (verified: no cross-call history bleed).
- [ ] Consistency guarantee holds: `search(k=3).ids == ask.retrieved_doc_ids` for the same
      `(query, mode, position)`.
- [ ] All three resources resolve; `reading_companion` prompt renders with correct position text.
- [ ] Transport is **Streamable HTTP** at `/mcp`; server is **authless**.
- [ ] Deployed to a public HTTPS host; **addable as a custom connector in Claude** and the hero
      demo works (one spoiler-safe page question via `ask`; one lore lookup via `search`).
- [ ] `README.md` connector instructions verified end-to-end.
- [ ] No domain logic in this repo — confirmed thin adapter (forwards JSON + accumulates one SSE).
