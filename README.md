# pepper-carrot-mcp

A thin **MCP server** that wraps the deployed [Pepper & Carrot Reading Companion](https://pepper-carrot-ai-flipbook.devcloudweb.com/)
RAG app and exposes it to MCP clients (including Claude as a custom connector).

It is a **thin adapter**: it holds no domain logic. All retrieval/spoiler/generation logic
stays in the backend app; this server forwards JSON and accumulates one SSE stream.

## What it exposes

| Primitive | Kind | Backs onto (app) |
|---|---|---|
| `search(query, mode, k, current_episode?, current_page?)` | tool | `POST /api/retrieve` — the retrieval instrument (ranked chunks + scores + text) |
| `ask(question, mode, episode_slug?, current_page?, session_id?)` | tool | `POST /api/sessions` → `PATCH` → `POST .../messages` (SSE) — the **real** user-facing answer |
| `episodes://catalog` | resource | `GET /api/episodes` |
| `episode://{slug}` | resource | `GET /api/episodes/{slug}` |
| `worldgraph://{slug}/{page}` | resource | `GET /api/world-graph` |
| `reading_companion(episode_slug, page)` | prompt | encodes the spoiler-safe mode/position contract |

- **Transport:** Streamable HTTP (not SSE). Served at `/mcp`.
- **Auth:** authless — the corpus is CC BY 4.0 public data; the app's rate limits are the ceiling.
- **Tooling:** FastMCP.

## Add as a custom connector in Claude

Point a custom connector at `https://<this-host>/mcp`. `search`, `ask`, the three resources,
and the `reading_companion` prompt appear.

## Docs

- [`docs/DESIGN.md`](./docs/DESIGN.md) — full server design + the repo-to-repo HTTP contract.
- [`docs/BUILD_PLAN.md`](./docs/BUILD_PLAN.md) — build steps + Definition of Done.

## Related repos

- `pepper-carrot-companion-workshop` — the backend app (adds `POST /api/retrieve`; see its
  ADR `docs/decisions/0006-retrieval-endpoint.md`).
- `pepper-carrot-eval` — the MCP **client** / evaluator that consumes `search` + `ask`.

## Config

`PCC_API_BASE_URL=https://pepper-carrot-ai-flipbook-workshop.fly.dev`
