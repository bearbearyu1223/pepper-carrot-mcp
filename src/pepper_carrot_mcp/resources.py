"""MCP resources — read-only comic content for the connector demo.

Pure proxies of the app's existing read endpoints, serialized as JSON text.
Wiki entity summaries aren't HTTP-exposed, so they're reachable via the
`search(mode="wiki")` tool rather than as resources.
"""

from __future__ import annotations

import json
from typing import Any

from .backend import get_backend


async def episodes_catalog() -> str:
    """The episode catalog: slug, number, page_count, and summary for each."""
    episodes = await get_backend().episodes()
    return _json({"episodes": episodes})


async def episode_detail(slug: str) -> str:
    """Full detail for one episode: page metadata + character roster."""
    return _json(await get_backend().episode(slug))


async def world_graph(slug: str, page: int) -> str:
    """Spoiler-aware world graph (entities + relationships) at a reading position."""
    return _json(await get_backend().world_graph(slug, int(page)))


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2)
