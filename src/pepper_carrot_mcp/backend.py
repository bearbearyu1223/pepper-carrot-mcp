"""HTTP adapter over the deployed Pepper & Carrot backend.

This is the only place that talks to the app. It is framework-independent (no
FastMCP imports) so the fiddly bits — the SSE accumulation in `stream_answer`
and the response mapping in `retrieve` — are unit-testable against an
`httpx.MockTransport` without standing up an MCP server.

`ask` replays the exact browser flow (create session → set page → stream the
chat SSE), so the answer it returns is byte-for-byte what a real reader receives.
"""

from __future__ import annotations

import json
from typing import Any

import httpx

from .config import get_config


class BackendError(RuntimeError):
    """A backend call failed, or the chat stream emitted an `error` event."""

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.code = code


class BackendClient:
    """Async client for the app's REST + SSE surface.

    A `transport` can be injected for tests (an `httpx.MockTransport`); in
    production it's left `None` so httpx uses the real network transport.
    """

    def __init__(
        self,
        base_url: str,
        *,
        http_timeout: float = 15.0,
        ask_timeout: float = 120.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base = base_url.rstrip("/")
        self._ask_timeout = ask_timeout
        self._client = httpx.AsyncClient(timeout=http_timeout, transport=transport)

    async def aclose(self) -> None:
        await self._client.aclose()

    # ─── retrieval (Tool 1) ──────────────────────────────────────────────────

    async def retrieve(
        self,
        *,
        mode: str,
        query: str,
        k: int,
        current_episode: int | None = None,
        current_page: int | None = None,
    ) -> dict[str, Any]:
        """POST /api/retrieve → ranked chunks + scores + metadata + text."""
        payload: dict[str, Any] = {"mode": mode, "query": query, "k": k}
        if current_episode is not None:
            payload["current_episode"] = current_episode
        if current_page is not None:
            payload["current_page"] = current_page
        resp = await self._client.post(f"{self._base}/api/retrieve", json=payload)
        resp.raise_for_status()
        return _as_dict(resp.json())

    # ─── read endpoints (resources) ──────────────────────────────────────────

    async def episodes(self) -> list[dict[str, Any]]:
        resp = await self._client.get(f"{self._base}/api/episodes")
        resp.raise_for_status()
        body = _as_dict(resp.json())
        episodes = body.get("episodes", [])
        return episodes if isinstance(episodes, list) else []

    async def episode(self, slug: str) -> dict[str, Any]:
        resp = await self._client.get(f"{self._base}/api/episodes/{slug}")
        resp.raise_for_status()
        return _as_dict(resp.json())

    async def world_graph(self, slug: str, page: int) -> dict[str, Any]:
        resp = await self._client.get(
            f"{self._base}/api/world-graph",
            params={"episode_slug": slug, "page": page},
        )
        resp.raise_for_status()
        return _as_dict(resp.json())

    # ─── full pipeline (Tool 2) ──────────────────────────────────────────────

    async def create_session(self, episode_slug: str) -> str:
        resp = await self._client.post(
            f"{self._base}/api/sessions", json={"episode_slug": episode_slug}
        )
        resp.raise_for_status()
        return str(_as_dict(resp.json())["session_id"])

    async def set_page(self, session_id: str, page: int) -> None:
        resp = await self._client.patch(
            f"{self._base}/api/sessions/{session_id}", json={"current_page": page}
        )
        resp.raise_for_status()

    async def ask(
        self,
        *,
        question: str,
        mode: str,
        episode_slug: str,
        current_page: int,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        """Replay the real chat flow and return the accumulated answer.

        A fresh session is created per call by default — the chat pipeline
        replays prior turns into the prompt, so reusing a session would
        contaminate an evaluation. Pass `session_id` only for a conversational
        demo where continuity is wanted.
        """
        if session_id is None:
            session_id = await self.create_session(episode_slug)
        await self.set_page(session_id, current_page)
        result = await self.stream_answer(
            session_id=session_id, mode=mode, message=question
        )
        result.update(
            {
                "mode": mode,
                "episode_slug": episode_slug,
                "current_page": current_page,
                "session_id": session_id,
            }
        )
        return result

    async def stream_answer(
        self, *, session_id: str, mode: str, message: str, spread: bool = False
    ) -> dict[str, Any]:
        """Consume the chat SSE stream into one answer + the `done` payload.

        Accumulates `token` events; captures the `retrieved_doc_ids` and
        `suggestions` carried by the terminal `done` event; raises
        `BackendError` on an `error` event.
        """
        url = f"{self._base}/api/sessions/{session_id}/messages"
        payload = {"mode": mode, "message": message, "spread": spread}
        answer: list[str] = []
        done: dict[str, Any] = {}

        async with self._client.stream(
            "POST",
            url,
            json=payload,
            timeout=self._ask_timeout,
            headers={"accept": "text/event-stream"},
        ) as resp:
            resp.raise_for_status()
            event: str | None = None
            data_lines: list[str] = []
            async for raw in resp.aiter_lines():
                line = raw.rstrip("\r")
                if line == "":  # blank line terminates one event
                    if event is not None:
                        _dispatch(event, "\n".join(data_lines), answer, done)
                    event, data_lines = None, []
                    continue
                if line.startswith(":"):  # comment / heartbeat ping
                    continue
                if line.startswith("event:"):
                    event = line[len("event:") :].strip()
                elif line.startswith("data:"):
                    data_lines.append(line[len("data:") :].lstrip(" "))
            # Flush a trailing event that wasn't followed by a blank line.
            if event is not None:
                _dispatch(event, "\n".join(data_lines), answer, done)

        return {
            "answer": "".join(answer),
            "retrieved_doc_ids": done.get("retrieved_doc_ids", []),
            "suggestions": done.get("suggestions", []),
        }


def _dispatch(
    event: str, data: str, answer: list[str], done: dict[str, Any]
) -> None:
    """Apply one parsed SSE event to the accumulators."""
    if not data:
        return
    try:
        parsed = json.loads(data)
    except json.JSONDecodeError:
        return
    if not isinstance(parsed, dict):
        return
    if event == "token":
        text = parsed.get("text")
        if isinstance(text, str):
            answer.append(text)
    elif event == "done":
        done.update(parsed)
    elif event == "error":
        raise BackendError(
            str(parsed.get("message", "chat stream error")),
            code=parsed.get("code"),
        )


def _as_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


_backend: BackendClient | None = None


def get_backend() -> BackendClient:
    """Lazily-built shared client, sized from config. Tools call this."""
    global _backend
    if _backend is None:
        cfg = get_config()
        _backend = BackendClient(
            cfg.api_base_url,
            http_timeout=cfg.http_timeout,
            ask_timeout=cfg.ask_timeout,
        )
    return _backend
