# pepper-carrot-mcp — Design

Status: **approved, not yet built.** This is the MCP **server** half of a two-part portfolio
piece (the other half is `pepper-carrot-eval`, the MCP client). It demonstrates the **server
side of MCP**.

## 1. Goal & posture

Wrap the deployed Pepper & Carrot RAG app as a **thin adapter** that exposes two tools — one for
**retrieval** eval, one for **end-to-end answer** eval — plus comic resources and one prompt.
The server holds **zero domain logic**; it forwards JSON and accumulates one SSE stream.

- **Transport:** Streamable HTTP (not SSE), served at `/mcp`.
- **Auth:** authless (CC BY 4.0 public data; the app's per-IP rate limits are the real ceiling).
- **Tooling:** FastMCP (decorator registration, schema-from-type-hints, first-class
  Streamable-HTTP ASGI). Raw `mcp` SDK is the fallback, not the pick.
- **Deploy:** independent HTTPS, separate from the backend (own Fly app / Render / Railway).

## 2. Relevant facts from the app (Phase-1 recon)

- Live backend: `https://pepper-carrot-ai-flipbook-workshop.fly.dev`. Routes:
  `GET /api/episodes`, `GET /api/episodes/{slug}`, `POST /api/sessions`,
  `PATCH /api/sessions/{session_id}`, `POST /api/sessions/{session_id}/messages` (SSE),
  `GET /api/world-graph`, `GET /health`.
- Providers in production: **Anthropic** `claude-haiku-4-5` (generation) + **Voyage**
  `voyage-4-lite` (embeddings).
- 12 episodes ingested (ep01–ep12), 3–9 pages each.
- **No retrieval-only endpoint exists today** — retrieval is internal to the orchestrator and
  only bare Chroma IDs (`retrieved_doc_ids`) leak out via the `done` SSE event. → `search`
  requires the app to add `POST /api/retrieve` (the project's only backend change; see the app
  repo's ADR `0006-retrieval-endpoint.md`).
- The chat endpoint is **stateful + SSE**: it needs a session (`POST /api/sessions`), a page
  position (`PATCH`), and a `mode` (`page`|`wiki`, user-chosen — the model never picks it).
- Production retrieval `k` is **3** for both modes (`_PAGE_K = _WIKI_K = 3`).
- Spoiler boundary is lexicographic on `(episode, page)` and is **structural** (built from the
  session row, never the message). `search` exposes the position as explicit params so an
  evaluator can probe it deterministically; the retrieval *logic* is byte-identical to
  production.

## 3. Architecture decision — "1 + 1"

| Tool | How it's served | App change |
|---|---|---|
| `search` | proxies **one new** `POST /api/retrieve` | **the only new endpoint** |
| `ask` | **MCP-side orchestration** of the existing `POST /api/sessions` → `PATCH` → `POST .../messages` (SSE) | none |

Rationale for `ask` as orchestration (not a new `/api/ask`): it replays the exact route the
React app hits → strongest "this is the real user answer" claim; keeps total app change at one
endpoint; complexity lives in this adapter (code we control), not the app; and the real `done`
event hands us `retrieved_doc_ids` for free (the linchpin of failure attribution downstream).

## 4. Repo layout

```
pepper-carrot-mcp/
├── README.md
├── pyproject.toml             # fastmcp, httpx, pydantic
├── .env.example               # PCC_API_BASE_URL, timeouts, k clamp, default episode
├── Dockerfile                 # runs the Streamable-HTTP ASGI app
├── fly.toml                   # independent HTTPS deploy
├── src/pepper_carrot_mcp/
│   ├── server.py              # FastMCP() instance + entrypoint; registers tools/resources/prompt
│   ├── config.py              # base URL, timeouts, default episode, k clamp
│   ├── backend.py             # async httpx adapter: retrieve(), ask() [SSE consumer], episodes(), world_graph()
│   ├── tools.py               # search(), ask()
│   ├── resources.py           # episodes catalog / episode detail / world-graph
│   └── prompts.py             # reading_companion
└── tests/
    └── test_backend.py        # SSE-frame accumulation + /api/retrieve mapping (fake httpx transport)
```

## 5. Tool 1 — `search` (retrieval instrument)

```python
@mcp.tool()
async def search(
    query: str,
    mode: Literal["page", "wiki"] = "wiki",
    k: int = 5,                           # clamp 1..20; production uses 3
    current_episode: int | None = None,   # REQUIRED when mode == "page"
    current_page: int | None = None,      # REQUIRED when mode == "page"
) -> dict: ...
```

- Pure proxy of `POST /api/retrieve`. Validates `mode=="page" ⇒ position present` before calling.
- Returns verbatim: ranked `chunks` with `chroma_id`, `source_table`, `source_id`, `score`
  (`1 - cosine_distance`), `metadata` (`episode_number`, `page_number`, …), and canonical `text`.
- `mode` defaults to `wiki` (no position needed for a casual connector user). Default `k=5`
  for humans; the evaluator overrides (`k∈{1,3,5,10}` for recall curves; `k=3` to mirror prod).

**Return shape**
```json
{ "mode": "page",
  "query": "...",
  "boundary": {"current_episode": 2, "current_page": 3},
  "chunks": [
    {"rank": 1, "chroma_id": "...", "source_table": "pages", "source_id": "uuid",
     "score": 0.83, "metadata": {"episode_number": 1, "page_number": 10}, "text": "..."}
  ] }
```

## 6. Tool 2 — `ask` (end-to-end instrument)

```python
@mcp.tool()
async def ask(
    question: str,
    mode: Literal["page", "wiki"] = "page",
    episode_slug: str | None = None,   # defaults to the latest episode
    current_page: int | None = None,   # defaults to that episode's last page
    session_id: str | None = None,     # demo-only continuation; OMIT for eval
) -> dict: ...
```

Inside `backend.py`:
1. `POST /api/sessions {episode_slug}` → `session_id` (unless one is passed).
2. `PATCH /api/sessions/{id} {current_page}` → sets the spoiler boundary.
3. `POST /api/sessions/{id}/messages {mode, message}` with `Accept: text/event-stream`;
   consume frames, accumulate `token.text`, capture `done`, raise on `error`.

**Return shape**
```json
{ "answer": "<accumulated tokens>",
  "mode": "page", "episode_slug": "ep02-rainbow-potions", "current_page": 3,
  "retrieved_doc_ids": ["..."],
  "suggestions": [{"mode": "page", "text": "..."}, {"mode": "wiki", "text": "..."}] }
```

Two behaviors that matter for eval:
- **Fresh session per call by default.** `HISTORY_TURNS=5` would replay prior turns into the
  prompt and contaminate results, so eval always gets a clean session. `session_id` passthrough
  is for the conversational demo only.
- **`episode_slug`/`current_page` always required by the app** (a session is per-episode and
  `_load_context` joins to a real `Page`). Wiki *answers* are position-independent; the tool
  defaults the context (latest episode, last page) and the evaluator passes it explicitly.

## 7. Resources (connector demo)

Pure proxies of existing read endpoints — no new endpoints:

| URI | Backs onto | Content |
|---|---|---|
| `episodes://catalog` | `GET /api/episodes` | slug, number, page_count, summary (×12) |
| `episode://{slug}` | `GET /api/episodes/{slug}` | page metadata + character roster |
| `worldgraph://{slug}/{page}` | `GET /api/world-graph?episode_slug=&page=` | spoiler-aware entities + relationships |

Wiki entity summaries are not HTTP-exposed, so they are not resources — their content is reachable
via `search(mode="wiki")`. Resources serve the connector demo; the evaluator builds gold from the
corpus snapshot, not from resources.

## 8. Prompt — `reading_companion`

```python
@mcp.prompt()
def reading_companion(episode_slug: str, page: int) -> list[Message]: ...
```
Returns a primed user turn encoding the spoiler-safe contract: page mode + `current_episode`/
`current_page` for story questions, wiki mode for lore. This is the one thing a naive caller
gets wrong, so it's the highest-value prompt.

## 9. Repo-to-repo HTTP contract

| Server primitive | App endpoint(s) | New? |
|---|---|---|
| `search` | `POST /api/retrieve` | **NEW** |
| `ask` | `POST /api/sessions` → `PATCH /api/sessions/{id}` → `POST /api/sessions/{id}/messages` (SSE) | existing |
| `episodes://catalog` | `GET /api/episodes` | existing |
| `episode://{slug}` | `GET /api/episodes/{slug}` | existing |
| `worldgraph://{slug}/{page}` | `GET /api/world-graph` | existing |

### `POST /api/retrieve` contract (implemented in the app repo)
```
Request:  { "mode": "page"|"wiki", "query": str(1..2000), "k": int(1..20)=5,
            "current_episode": int|null, "current_page": int|null }   # position required iff page
200:      { "mode", "boundary": {...}|null,
            "chunks": [ {chroma_id, source_table, source_id, score, metadata, text} ] }
Errors:   400 (page mode w/o position; empty/long query) · 422 · 429 · 503
```

## 10. Failure-attribution bridge (used by the evaluator)

Because `ask` returns `retrieved_doc_ids` and `search` returns the same retrieval *with*
scores+text (identical `RetrievalService.retrieve` code path), the evaluator can reconcile what
generation saw vs. what was gold. The server should preserve the guarantee that
`search(k=3).ids == ask.retrieved_doc_ids` for the same `(query, mode, position)`.
