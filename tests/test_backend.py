"""Tests for the two bug-prone seams in the backend adapter.

`stream_answer` accumulates the chat SSE into one answer + the `done` payload —
the place token framing hides bugs. `retrieve` and `ask` are exercised against an
`httpx.MockTransport` so the whole flow (session create → set page → SSE) runs
with no network and no MCP server. `tools.search` validation is pure.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from pepper_carrot_mcp import tools
from pepper_carrot_mcp.backend import BackendClient, BackendError

_BASE = "http://test"


def _sse(*events: tuple[str, dict[str, Any]]) -> bytes:
    """Render (event, data) pairs as an SSE byte stream."""
    chunks = [f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events]
    return "".join(chunks).encode()


def _client(handler: Any) -> BackendClient:
    return BackendClient(_BASE, transport=httpx.MockTransport(handler))


async def test_retrieve_maps_response() -> None:
    canned = {
        "mode": "wiki",
        "boundary": None,
        "chunks": [
            {"rank": 1, "chroma_id": "c1", "source_table": "wiki", "source_id": "s1",
             "score": 0.9, "metadata": {"source_table": "wiki"}, "text": "Chaosah ..."}
        ],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/retrieve"
        assert json.loads(request.content)["mode"] == "wiki"
        return httpx.Response(200, json=canned)

    backend = _client(handler)
    try:
        out = await backend.retrieve(mode="wiki", query="what is Chaosah?", k=3)
        assert out["chunks"][0]["score"] == 0.9
        assert out["chunks"][0]["text"].startswith("Chaosah")
    finally:
        await backend.aclose()


async def test_stream_answer_accumulates_tokens_and_done() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/messages")
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse(
                ("token", {"text": "Hello "}),
                ("token", {"text": "world"}),
                ("done", {"message_id": "m1", "retrieved_doc_ids": ["p1"],
                          "suggestions": [{"mode": "page", "text": "What next"}]}),
            ),
        )

    backend = _client(handler)
    try:
        out = await backend.stream_answer(session_id="sess", mode="page", message="hi")
        assert out["answer"] == "Hello world"
        assert out["retrieved_doc_ids"] == ["p1"]
        assert out["suggestions"] == [{"mode": "page", "text": "What next"}]
    finally:
        await backend.aclose()


async def test_stream_answer_raises_on_error_event() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            content=_sse(("error", {"code": "boom", "message": "it broke"})),
        )

    backend = _client(handler)
    try:
        with pytest.raises(BackendError) as exc:
            await backend.stream_answer(session_id="sess", mode="page", message="hi")
        assert exc.value.code == "boom"
    finally:
        await backend.aclose()


async def test_ask_replays_session_flow() -> None:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        seen.append(f"{request.method} {path}")
        if path == "/api/sessions" and request.method == "POST":
            return httpx.Response(200, json={"session_id": "sess-1", "current_page": 1})
        if path == "/api/sessions/sess-1" and request.method == "PATCH":
            assert json.loads(request.content)["current_page"] == 3
            return httpx.Response(200, json={"ok": True})
        if path.endswith("/messages"):
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=_sse(
                    ("token", {"text": "An answer."}),
                    ("done", {"retrieved_doc_ids": ["p2"], "suggestions": []}),
                ),
            )
        return httpx.Response(404)

    backend = _client(handler)
    try:
        out = await backend.ask(
            question="who is here?", mode="page",
            episode_slug="ep02-rainbow-potions", current_page=3,
        )
        assert out["answer"] == "An answer."
        assert out["retrieved_doc_ids"] == ["p2"]
        assert out["episode_slug"] == "ep02-rainbow-potions"
        assert out["current_page"] == 3
        assert out["session_id"] == "sess-1"
        # Flow ran in order: create → patch page → stream.
        assert seen == [
            "POST /api/sessions",
            "PATCH /api/sessions/sess-1",
            "POST /api/sessions/sess-1/messages",
        ]
    finally:
        await backend.aclose()


async def test_search_tool_requires_position_for_page_mode() -> None:
    with pytest.raises(ValueError, match="page mode requires"):
        await tools.search(query="who is here?", mode="page")
