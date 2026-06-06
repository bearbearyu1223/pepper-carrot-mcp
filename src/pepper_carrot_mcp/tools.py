"""The two MCP tools: `search` (retrieval) and `ask` (full pipeline).

Thin wrappers over `BackendClient` plus the small amount of input policy that
belongs at the tool boundary: page mode requires a reader position; `k` is
clamped; `ask`'s reading context is defaulted when omitted.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from pydantic import Field

from .backend import BackendClient, get_backend
from .config import get_config

Mode = Literal["page", "wiki"]


async def search(
    query: Annotated[str, Field(description="The search query.")],
    mode: Annotated[
        Mode, Field(description="'page' (spoiler-filtered comic pages) or 'wiki' (universe lore).")
    ] = "wiki",
    k: Annotated[int, Field(description="How many chunks to return (clamped to 1..k_max).")] = 5,
    current_episode: Annotated[
        int | None, Field(description="Reader's episode number. REQUIRED for page mode.")
    ] = None,
    current_page: Annotated[
        int | None, Field(description="Reader's current page. REQUIRED for page mode.")
    ] = None,
) -> dict[str, Any]:
    """Search the Pepper & Carrot corpus and return ranked chunks with scores.

    The retrieval instrument: proxies the app's retrieval endpoint and returns
    each chunk's similarity score, metadata (episode/page or wiki source), and
    canonical text. Page mode is spoiler-filtered at the reader's position —
    nothing past `(current_episode, current_page)` can come back — so both
    position arguments are required for page mode. Wiki mode is unfiltered.
    """
    if mode == "page" and (current_episode is None or current_page is None):
        raise ValueError(
            "page mode requires current_episode and current_page (the spoiler boundary)"
        )
    cfg = get_config()
    k = max(1, min(k, cfg.k_max))
    return await get_backend().retrieve(
        mode=mode,
        query=query,
        k=k,
        current_episode=current_episode,
        current_page=current_page,
    )


async def ask(
    question: Annotated[str, Field(description="The reader's question.")],
    mode: Annotated[
        Mode, Field(description="'page' for story questions, 'wiki' for universe lore.")
    ] = "page",
    episode_slug: Annotated[
        str | None,
        Field(description="Episode to read in. Defaults to the latest ingested episode."),
    ] = None,
    current_page: Annotated[
        int | None,
        Field(description="Reader's page (the spoiler boundary). Defaults to the last page."),
    ] = None,
    session_id: Annotated[
        str | None,
        Field(description="Continue an existing conversation (demo only; omit for clean answers)."),
    ] = None,
) -> dict[str, Any]:
    """Ask the Pepper & Carrot companion and return the real, full-pipeline answer.

    The end-to-end instrument: replays the exact chat flow a reader's browser
    runs (open a session, set the page, stream the answer), so the returned
    `answer` is what a real user receives. Also returns `retrieved_doc_ids` (what
    generation actually saw) and the two follow-up `suggestions`. A fresh session
    is used per call unless `session_id` is given, so answers don't bleed across
    questions. Page-mode answers are spoiler-safe at the reader's position; wiki
    answers are position-independent.
    """
    backend = get_backend()
    resolved_slug, resolved_page = await _resolve_context(
        backend, episode_slug, current_page
    )
    return await backend.ask(
        question=question,
        mode=mode,
        episode_slug=resolved_slug,
        current_page=resolved_page,
        session_id=session_id,
    )


async def _resolve_context(
    backend: BackendClient, episode_slug: str | None, current_page: int | None
) -> tuple[str, int]:
    """Fill in a default episode (configured, else latest) and last page."""
    cfg = get_config()
    episodes = await backend.episodes()
    if not episodes:
        raise ValueError("no episodes are available from the backend")
    by_slug = {e["slug"]: e for e in episodes}

    slug = episode_slug or cfg.default_episode
    if slug is None:
        slug = max(episodes, key=lambda e: int(e["episode_number"]))["slug"]
    episode = by_slug.get(slug)
    if episode is None:
        raise ValueError(f"unknown episode_slug: {slug}")

    page = current_page if current_page is not None else int(episode["page_count"])
    return slug, page
